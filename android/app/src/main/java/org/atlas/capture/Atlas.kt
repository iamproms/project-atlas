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
    private val connected = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    override fun onCreate() {
        super.onCreate()
        val periodic = PeriodicWorkRequestBuilder<SyncWorker>(30, TimeUnit.MINUTES)
            .setConstraints(connected).build()
        WorkManager.getInstance(this).enqueueUniquePeriodicWork("reconcile", ExistingPeriodicWorkPolicy.KEEP, periodic)
    }

    fun sync() {
        val work = OneTimeWorkRequestBuilder<SyncWorker>().setConstraints(connected)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS).build()
        WorkManager.getInstance(this).enqueueUniqueWork("upload", ExistingWorkPolicy.APPEND_OR_REPLACE, work)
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
            } catch (_: IOException) {
                store.put("status", "Waiting to retry")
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
