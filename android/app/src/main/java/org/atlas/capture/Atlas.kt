package org.atlas.capture

import android.app.Application
import android.content.Context
import androidx.glance.appwidget.updateAll
import androidx.room.Room
import androidx.work.*
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.IOException
import java.util.concurrent.TimeUnit

class Atlas : Application() {
    val store by lazy { Store(Room.databaseBuilder(this, LocalDb::class.java, "capture.db").build()) }
    val api by lazy { Api(store, Vault(this)) }
    val network = Mutex()
    // USB reverse forwarding reaches loopback without a validated internet connection.
    private fun constraints() = if (BuildConfig.DEBUG) Constraints.NONE
        else Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    override fun onCreate() {
        super.onCreate()
        val periodic = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
            .setConstraints(constraints()).build()
        WorkManager.getInstance(this).enqueueUniquePeriodicWork("reconcile", ExistingPeriodicWorkPolicy.UPDATE, periodic)
    }

    fun sync(immediate: Boolean = false) {
        val work = OneTimeWorkRequestBuilder<SyncWorker>().setConstraints(constraints())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS).build()
        val name = if (immediate) "manual-sync" else "capture-upload"
        val policy = if (immediate) ExistingWorkPolicy.REPLACE else ExistingWorkPolicy.APPEND_OR_REPLACE
        WorkManager.getInstance(this).enqueueUniqueWork(name, policy, work)
    }

    suspend fun refresh() {
        runCatching { RoutineWidget().updateAll(this) }
        runCatching { MoneyWidget().updateAll(this) }
    }
}

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val app = applicationContext as Atlas
        val store = app.store
        val outcome = app.network.withLock {
            if (store.dao.read("identity") == null || store.dao.read("status") == "Signed out") {
                return@withLock Result.success()
            }
            try {
                reconcile(store, app.api::call)
                store.put("status", if (store.dao.queue().isEmpty()) "Up to date" else "Check pending changes")
                Result.success()
            } catch (_: LoginRequired) {
                store.put("status", "Sign in again")
                Result.success()
            } catch (e: IOException) {
                val reason = when {
                    e is ApiFailure -> "Server ${e.code} · retrying"
                    BuildConfig.DEBUG && store.dao.read("identity")?.contains("://127.0.0.1:") == true ->
                        "Check USB · retrying"
                    else -> "Waiting to retry"
                }
                store.put("status", reason)
                Result.retry()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                store.put("status", "Check connection or sign in again")
                Result.success()
            }
        }
        app.refresh()
        outcome
    }
}
