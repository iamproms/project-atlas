package org.atlas.capture

import androidx.room.*
import java.math.BigDecimal
import java.time.Instant
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.flow.Flow
import org.json.JSONArray
import org.json.JSONObject

fun uuid() = UUID.randomUUID().toString()
fun transferFee(input: String): Long? =
    if (input.isBlank() || Regex("0+([.]0{1,2})?").matches(input.trim())) 0L else kobo(input)

fun kobo(input: String): Long? {
    val value = input.trim()
    if (!Regex("[0-9]{1,17}(\\.[0-9]{1,2})?").matches(value)) return null
    return runCatching { BigDecimal(value).movePointRight(2).longValueExact() }.getOrNull()?.takeIf { it > 0 }
}
fun money(amount: Long) = "₦" + java.text.DecimalFormat("#,##0.00",
    java.text.DecimalFormatSymbols(java.util.Locale.US)).format(BigDecimal.valueOf(amount, 2))

fun JSONArray.objects() = List(length()) { getJSONObject(it) }
fun json(vararg pairs: Pair<String, Any>) = JSONObject(mapOf(*pairs))

@Entity
data class Cache(@PrimaryKey val name: String, val value: String)

@Entity(indices = [Index(value = ["id"], unique = true)])
data class Pending(
    @PrimaryKey(autoGenerate = true) val sequence: Long = 0,
    val id: String, val path: String, val body: String, val day: String,
    val error: String? = null, val conflict: String? = null
)

@Dao
interface Records {
    @Query("SELECT value FROM Cache WHERE name=:name") fun read(name: String): String?
    @Upsert fun save(cache: Cache)
    @Insert fun enqueue(operation: Pending)
    @Update fun update(operation: Pending)
    @Query("DELETE FROM Pending WHERE id=:id") fun remove(id: String)
    @Query("DELETE FROM Pending WHERE path=:path") fun removePath(path: String)
    @Query("SELECT * FROM Pending ORDER BY sequence") fun queue(): List<Pending>
    @Query("SELECT COUNT(*) FROM Cache UNION ALL SELECT COUNT(*) FROM Pending") fun changes(): Flow<List<Int>>
}

@Database(entities = [Cache::class, Pending::class], version = 1)
abstract class LocalDb : RoomDatabase() {
    abstract fun records(): Records
}

data class Routine(val id: String, val name: String, val section: String, val due: String,
                   val state: String, val revision: Int, val pending: Boolean) {
    val completed get() = state == "completed"
}
data class Account(val id: String, val name: String)
data class Today(
    val day: String, val items: List<Routine>, val accounts: List<Account>, val cached: Boolean,
    val spending: String, val count: Int, val queue: List<Pending>, val status: String,
    val category: String, val account: String, val privacy: Boolean, val identity: String?,
    val categories: List<String> = listOf("Food"),
    val incomeCategories: List<String> = emptyList(),
    val incomeCategory: String? = null, val incomeAccount: String? = null,
    val transferAccount: String? = null, val destination: String? = null
) {
    val progress get() = "${items.count { it.completed }} of ${items.size} done"
    val sync get() = syncLabel(queue, status)
    val routineSync get() = syncLabel(queue.filter { it.path.startsWith("routine-occurrences/") }, status)
    val spendingLabel: String get() {
        val expenses = queue.filter { it.path.endsWith("transactions") }
        return if (expenses.isEmpty()) "$count " + if (count == 1) "purchase" else "purchases"
        else "${expenses.size} pending"
    }
}

private fun syncLabel(pending: List<Pending>, status: String): String {
    if (pending.isEmpty()) return if (status == "Check pending changes") "Synced" else status
    val reason = when {
        pending.any { it.conflict != null } -> "Review conflict"
        pending.any { it.error != null } -> "Review in Atlas"
        status == "Up to date" || status == "Check pending changes" -> "Saved locally"
        else -> status
    }
    return "${pending.size} pending · $reason"
}

fun occurrence(id: String, day: String) = "routine-occurrences/$id/$day"

class Store internal constructor(val dao: Records, private val transaction: (() -> Unit) -> Unit) {
    constructor(db: LocalDb) : this(db.records(), { block -> db.runInTransaction(Runnable(block)) })

    private fun <T : Any> atomic(block: () -> T): T {
        var value: T? = null
        transaction { value = block() }
        return checkNotNull(value)
    }

    fun put(key: String, value: String) = dao.save(Cache(key, value))
    fun zone(): ZoneId = ZoneId.of(dao.read("zone") ?: "Africa/Lagos")
    fun day(now: Instant = Instant.now()) = now.atZone(zone()).toLocalDate().toString()

    fun categories(): List<String> {
        val names = JSONArray(dao.read("categories") ?: "[]")
        return (listOf("Food") + List(names.length()) { names.getString(it) } +
            listOfNotNull(dao.read("category"))).distinctBy { it.lowercase() }
    }

    fun incomeCategories(): List<String> {
        val names = JSONArray(dao.read("income_categories") ?: "[]")
        return List(names.length()) { names.getString(it) }
    }

    fun today(): Today = atomic {
        val date = day()
        val pending = dao.queue()
        val cached = dao.read("routine:$date")
        val items = JSONArray(cached ?: "[]").objects().map { item ->
            val rule = item.getJSONObject("schedule")
            val id = rule.getString("item_id")
            Routine(id, rule.getString("name"), rule.getString("section"),
                if (rule.isNull("due")) "" else rule.getString("due"),
                item.getString("state"), item.getInt("revision"),
                pending.any { it.path == occurrence(id, date) })
        }
        val accounts = JSONArray(dao.read("accounts") ?: "[]").objects().map {
            Account(it.getString("id"), it.getString("name"))
        }
        val amounts = JSONObject(dao.read("expenses:$date") ?: "{}")
        val sum = amounts.keys().asSequence().fold(0L) { acc, key -> Math.addExact(acc, amounts.getLong(key)) }
        Today(date, items, accounts, cached != null,
            if (dao.read("synced:$date") == null) "—" else money(sum), amounts.length(),
            pending, dao.read("status") ?: "Waiting for sync", dao.read("category") ?: "Food",
            dao.read("account").orEmpty(), dao.read("privacy") == "true", dao.read("identity"), categories(),
            incomeCategories(), dao.read("income_category"), dao.read("income_account"),
            dao.read("transfer_account"), dao.read("destination"))
    }

    private fun enqueue(path: String, date: String, body: JSONObject) {
        val id = uuid()
        body.put("operation_id", id)
        dao.enqueue(Pending(id = id, path = path, body = body.toString(), day = date))
    }

    fun change(date: String, id: String, revision: Int, state: String) = transaction {
        val now = Instant.now()
        require(date == day(now) && state in listOf("completed", "unrecorded", "missed"))
        val rows = JSONArray(requireNotNull(dao.read("routine:$date")))
        val row = rows.objects().first { it.getJSONObject("schedule").getString("item_id") == id }
        require(row.getInt("revision") == revision)
        val body = json("expected_revision" to revision, "state" to state)
        if (state == "completed") body.put("completed_at", now.toString())
        enqueue(occurrence(id, date), date, body)
        row.put("revision", revision + 1).put("state", state)
        put("routine:$date", rows.toString())
    }

    fun purchase(amount: String, description: String, category: String, account: String,
                 kind: String = "expense", destination: String? = null, fee: String = "") = transaction {
        val value = requireNotNull(kobo(amount))
        val ids = JSONArray(dao.read("accounts") ?: "[]").objects().map { it.getString("id") }
        require(account in ids && description.length <= 255)
        require(kind == "expense" || (kind in listOf("income", "transfer") && incomeCategories().isNotEmpty()))
        val now = Instant.now()
        val date = day(now)
        val id = uuid()
        val body = json("id" to id, "account_id" to account, "amount_kobo" to value,
            "occurred_at" to now.toString(), "description" to description.trim())
        val prefix = if (kind == "expense") "" else "${kind}_"
        if (kind != "expense") body.put("type", kind)
        val charge = if (kind == "transfer") requireNotNull(transferFee(fee)) else 0L
        require(value <= 9007199254740991L - charge)
        if (kind == "transfer") {
            require(destination != null && destination in ids && destination != account)
            body.put("destination_id", destination).put("fee_kobo", charge)
            put("destination", destination)
        } else {
            require(category.isNotBlank() && category.length <= 50)
            val names = if (kind == "income") incomeCategories() else categories()
            val label = names.find { it.equals(category.trim(), true) } ?: category.trim()
            body.put("category", label)
            put(prefix + "categories", JSONArray((names + label).distinct()).toString())
            put(prefix + "category", label)
        }
        enqueue(if (kind == "expense") "transactions" else "finance/transactions", date, body)
        val spent = if (kind == "expense") value else charge
        if (spent > 0) {
            val expenses = JSONObject(dao.read("expenses:$date") ?: "{}")
            put("expenses:$date", expenses.put(id, spent).toString())
        }
        put(prefix + "account", account)
    }

    fun merge(date: String, rows: JSONArray, amounts: JSONObject?) = transaction {
        val pending = dao.queue().filter { it.day == date }
        val current = JSONArray(dao.read("routine:$date") ?: "[]").objects()
        val byId = current.associateBy { it.getJSONObject("schedule").getString("item_id") }
        rows.objects().forEachIndexed { i, row ->
            val id = row.getJSONObject("schedule").getString("item_id")
            if (pending.any { it.path == occurrence(id, date) }) byId[id]?.let { rows.put(i, it) }
        }
        put("routine:$date", rows.toString())
        if (amounts != null) {
            pending.filter { it.path.endsWith("transactions") }.forEach {
                val body = JSONObject(it.body)
                val spent = if (it.path == "transactions") body.getLong("amount_kobo") else body.optLong("fee_kobo")
                if (spent > 0) amounts.put(body.getString("id"), spent)
            }
            put("expenses:$date", amounts.toString())
            put("synced:$date", "true")
        }
    }

    fun resolve(operation: Pending, overwrite: Boolean) = transaction {
        val queue = dao.queue()
        require(operation in queue)
        if (operation.conflict == null) {
            dao.update(operation.copy(error = null))
        } else {
            val server = JSONObject(operation.conflict)
            val version = server.getInt("revision")
            val latest = JSONObject(queue.last { it.path == operation.path }.body)
            val rows = JSONArray(requireNotNull(dao.read("routine:${operation.day}")))
            val row = rows.objects().first {
                occurrence(it.getJSONObject("schedule").getString("item_id"), operation.day) == operation.path
            }
            dao.removePath(operation.path)
            if (overwrite) enqueue(operation.path, operation.day, latest.put("expected_revision", version))
            row.put("revision", if (overwrite) version + 1 else version)
            row.put("state", (if (overwrite) latest else server).getString("state"))
            put("routine:${operation.day}", rows.toString())
        }
    }
}
