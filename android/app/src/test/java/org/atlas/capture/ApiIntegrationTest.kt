package org.atlas.capture

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI

class ApiIntegrationTest {
    @Test fun roundTrip() {
        val setup = System.getenv("ATLAS_ANDROID_TEST_KEY")
        assumeTrue(!setup.isNullOrBlank())
        val server = "http://127.0.0.1:8027"
        val email = "atlas-android@example.com"
        val password = uuid()
        val register = URI("$server/auth/register").toURL().openConnection() as HttpURLConnection
        register.requestMethod = "POST"
        register.doOutput = true
        register.setRequestProperty("setup-key", setup)
        register.setRequestProperty("Content-Type", "application/json")
        register.outputStream.use {
            it.write(json("email" to email, "full_name" to "Test", "password" to password).toString().toByteArray())
        }
        assertEquals(201, register.responseCode)
        register.disconnect()

        val memory = Memory()
        val store = Store(memory) { it() }
        val vault = object : TokenStore {
            var tokens = JSONObject()
            override fun read() = tokens
            override fun save(tokens: JSONObject) { this.tokens = tokens }
            override fun clear() { tokens = JSONObject() }
        }
        val api = Api(store, vault)
        api.login(server, email, password)
        val day = store.day()
        val account = uuid()
        api.call("POST", "/v2/accounts", json("id" to account, "name" to "Cash", "operation_id" to uuid()).toString())
        val task = uuid()
        api.call("POST", "/v2/routine-items", json("name" to "Walk", "item_id" to task, "section" to "morning",
            "effective" to day, "weekdays" to JSONArray((1..7).toList()), "expected_revision" to 0,
            "operation_id" to uuid()).toString())
        reconcile(store, api::call)
        store.change(day, task, 0, "completed")
        store.purchase("1500.05", "Lunch", "Food", account)
        vault.tokens.put("access_token", "expired")
        assertThrows(IOException::class.java) {
            reconcile(store) { method, path, body ->
                val result = api.call(method, path, body)
                if (method == "POST") throw IOException("Lost response")
                result
            }
        }
        assertEquals("transactions", memory.queue().single().path)
        reconcile(store, api::call)
        assertEquals(1, store.today().count)
        assertEquals("₦1,500.05", store.today().spending)
        assertTrue(store.today().items.single().completed)
        val destination = uuid()
        api.call("POST", "/v2/accounts", json("id" to destination, "name" to "OPay", "operation_id" to uuid()).toString())
        reconcile(store, api::call)
        store.purchase("7000", "", "Gift", account, "income")
        store.purchase("3000", "", "", account, "transfer", destination, "10")
        reconcile(store, api::call)
        assertTrue(memory.queue().isEmpty())
        assertEquals("₦1,510.05", store.today().spending)
        store.change(day, task, 1, "unrecorded")
        api.call("PUT", "/v2/" + occurrence(task, day),
            json("state" to "missed", "expected_revision" to 1, "operation_id" to uuid()).toString())
        reconcile(store, api::call)
        assertNotNull(memory.queue().single().conflict)
        store.resolve(memory.queue().single(), false)
        reconcile(store, api::call)
        assertEquals("missed", store.today().items.single().state)
        assertTrue(memory.queue().isEmpty())
        api.logout()
    }
}
