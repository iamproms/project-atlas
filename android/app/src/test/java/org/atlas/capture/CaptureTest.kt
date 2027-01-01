package org.atlas.capture

import kotlinx.coroutines.flow.emptyFlow
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant

internal class Memory : Records {
    val values = mutableMapOf<String, String>()
    val operations = linkedMapOf<String, Pending>()
    override fun read(name: String) = values[name]
    override fun save(cache: Cache) { values[cache.name] = cache.value }
    override fun enqueue(operation: Pending) { check(operations.put(operation.id, operation) == null) }
    override fun update(operation: Pending) { operations[operation.id] = operation }
    override fun remove(id: String) { operations.remove(id) }
    override fun removePath(path: String) { operations.values.removeAll { it.path == path } }
    override fun queue() = operations.values.toList()
    override fun changes() = emptyFlow<List<Int>>()
}

class CaptureTest {
    @Test fun ledgerSpendsOnlyFees() {
        store.put("income_categories", """["Gift"]""")
        store.put("accounts", """[{"id":"a","name":"Kuda"},{"id":"b","name":"OPay"}]""")
        store.purchase("7000", "", "Gift", "a", "income")
        store.purchase("3000", "", "", "a", "transfer", "b", "10.01")
        store.merge(day, routines(), JSONObject())
        assertEquals("₦10.01", store.today().spending)
        assertEquals("b", store.today().destination)
        assertFalse(JSONObject(memory.queue().last().body).has("category"))
        assertThrows(IllegalArgumentException::class.java) { store.purchase("1", "", "", "a", "transfer", "a") }
    }
    private val memory = Memory()
    private val store = Store(memory) { it() }
    private val day = store.day()
    private val accounts = """[{"id":"cash","name":"Cash"}]"""
    private fun routines() = JSONArray("""[{"schedule":{"item_id":"walk","name":"Walk","section":"morning"},
        "state":"unrecorded","revision":0}]""")

    init {
        store.put("accounts", accounts)
        store.merge(day, routines(), JSONObject())
    }

    @Test fun widgetStatusSeparatesRoutinesAndSpending() {
        store.put("status", "Up to date")
        store.change(day, "walk", 0, "completed")
        assertEquals("1 pending · Saved locally", store.today().routineSync)
        assertEquals("0 purchases", store.today().spendingLabel)
        store.purchase("200", "", "Food", "cash")
        assertEquals("1 pending", store.today().spendingLabel)
        assertEquals("1 pending · Saved locally", store.today().routineSync)
        assertEquals("2 pending · Saved locally", store.today().sync)
    }

    @Test fun reuseOfflineCategories() {
        store.put("categories", """["Food","Transport"]""")
        store.purchase("10", "", " Books ", "cash")
        store.purchase("10", "", "books", "cash")
        assertEquals(listOf("Food", "Transport", "Books"), store.today().categories)
    }

    @Test fun exactMoney() {
        assertEquals(150005L, kobo("1500.05"))
        assertEquals(29L, kobo("0.29"))
        assertEquals("₦1,500.05", money(150005))
        listOf("0", "1.999", "-3", "NaN", "1e5", "92233720368547758.08").forEach { assertNull(kobo(it)) }
    }

    @Test fun transportPolicy() {
        assertEquals("https://atlas.example", origin("https://atlas.example/", false))
        assertEquals("http://127.0.0.1:8097", origin("http://127.0.0.1:8097", true))
        assertThrows(IllegalArgumentException::class.java) { origin("http://127.0.0.1", false) }
        assertThrows(IllegalArgumentException::class.java) { origin("http://atlas.example", true) }
        assertThrows(IllegalArgumentException::class.java) { origin("https://a:b@atlas.example", true) }
    }

    @Test fun explicitDateAndUndo() {
        assertEquals("2027-01-01", store.day(Instant.parse("2026-12-31T23:01:00Z")))
        store.change(day, "walk", 0, "completed")
        assertThrows(IllegalArgumentException::class.java) { store.change(day, "walk", 0, "completed") }
        store.change(day, "walk", 1, "unrecorded")
        assertEquals("unrecorded", store.today().items.single().state)
        assertEquals(listOf(0, 1), memory.queue().map { JSONObject(it.body).getInt("expected_revision") })
        assertTrue(memory.queue().all { it.path.endsWith(day) })
    }

    @Test fun lostAcknowledgmentKeepsOriginalIds() {
        store.purchase("1500", "Lunch", "Food", "cash")
        val op = memory.queue().single()
        val id = JSONObject(op.body).getString("id")
        assertThrows(IOException::class.java) { reconcile(store) { _, _, _ -> throw IOException() } }
        val reopened = Store(memory) { it() }
        assertEquals(op, reopened.today().queue.single())
        reopened.merge(day, routines(), json(id to 150000))
        assertEquals("₦1,500.00", reopened.today().spending)
        assertEquals(1, reopened.today().count)
    }

    @Test fun conflictPreservesLocalIntentWhileOtherWritesProceed() {
        store.change(day, "walk", 0, "completed")
        store.purchase("20.10", "", "Food", "cash")
        val oldId = memory.queue().first().id
        reconcile(store) { method, path, _ ->
            when {
                method == "PUT" -> throw ApiFailure(409, json("state" to "missed", "revision" to 4))
                method == "POST" -> "{}"
                path.endsWith("calendar") -> json("today" to day, "timezone" to "Africa/Lagos").toString()
                path.endsWith("accounts") -> accounts
                path.contains("transactions?") -> """[{"id":"saved","type":"expense","amount_kobo":2010}]"""
                else -> json("items" to routines()).toString()
            }
        }
        assertEquals("₦20.10", store.today().spending)
        assertTrue(store.today().items.single().completed)
        store.resolve(memory.queue().single(), true)
        assertNotEquals(oldId, memory.queue().single().id)
        assertEquals(4, JSONObject(memory.queue().single().body).getInt("expected_revision"))
    }
}
