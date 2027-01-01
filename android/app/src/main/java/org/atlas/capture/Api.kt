package org.atlas.capture

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.security.KeyStore
import java.time.LocalDate
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

interface TokenStore {
    fun save(tokens: JSONObject)
    fun read(): JSONObject
    fun clear()
}

class Vault(context: Context) : TokenStore {
    private val prefs = context.getSharedPreferences("session", Context.MODE_PRIVATE)
    private val alias = "atlas-session"
    private fun key(): SecretKey {
        val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        return keys.getKey(alias, null) as? SecretKey ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
            generateKey()
        }
    }
    override fun save(tokens: JSONObject) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val bytes = cipher.iv + cipher.doFinal(tokens.toString().toByteArray())
        check(prefs.edit().putString("tokens", Base64.encodeToString(bytes, Base64.NO_WRAP)).commit())
    }
    override fun read(): JSONObject {
        val bytes = Base64.decode(prefs.getString("tokens", null) ?: throw LoginRequired(), Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes, 0, 12))
        return JSONObject(String(cipher.doFinal(bytes, 12, bytes.size - 12), Charsets.UTF_8))
    }
    override fun clear() = check(prefs.edit().clear().commit())
}

fun origin(input: String, debug: Boolean): String {
    val uri = URI(input.trim().trimEnd('/'))
    require(uri.host != null && uri.userInfo == null && uri.query == null && uri.fragment == null)
    require(uri.scheme == "https" || (debug && uri.scheme == "http" && uri.host == "127.0.0.1"))
    return uri.toASCIIString()
}

class LoginRequired : Exception()
class ApiFailure(val code: Int, val detail: JSONObject?) : IOException()

class Api(private val store: Store, private val vault: TokenStore) {
    private fun request(base: String, method: String, path: String, token: String? = null,
                        body: String? = null, form: Boolean = false): String {
        val conn = URI(base + path).toURL().openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = 6000
            conn.readTimeout = 15000
            conn.instanceFollowRedirects = false
            conn.useCaches = false
            if (token != null) conn.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", if (form) "application/x-www-form-urlencoded" else "application/json")
                conn.outputStream.use { it.write(body.toByteArray()) }
            }
            val status = conn.responseCode
            if (status == 401) throw LoginRequired()
            if (status !in 200..299) {
                val error = conn.errorStream?.bufferedReader()?.use { it.readText() }
                throw ApiFailure(status, runCatching { JSONObject(error ?: "{}").optJSONObject("detail") }.getOrNull())
            }
            return conn.inputStream.bufferedReader().use { it.readText() }
        } finally { conn.disconnect() }
    }

    fun login(input: String, username: String, password: String) {
        val base = origin(input, BuildConfig.DEBUG)
        fun encode(value: String) = URLEncoder.encode(value, "UTF-8")
        val tokens = JSONObject(request(base, "POST", "/auth/login",
            body = "username=${encode(username.trim())}&password=${encode(password)}", form = true))
        val user = JSONObject(request(base, "GET", "/users/me", tokens.getString("access_token")))
        val identity = base + "#" + user.getString("id")
        val existing = store.dao.read("identity")
        require(existing == null || existing == identity) { "Different owner" }
        vault.save(tokens.put("identity", identity))
        store.put("identity", identity)
        store.put("status", "Waiting for sync")
    }

    fun call(method: String, path: String, body: String? = null): String {
        val tokens = vault.read()
        val identity = tokens.getString("identity")
        if (identity != store.dao.read("identity")) throw LoginRequired()
        val base = identity.substringBeforeLast('#')
        fun send(session: JSONObject) = request(base, method, path, session.getString("access_token"), body)
        return try { send(tokens) } catch (_: LoginRequired) {
            val updated = JSONObject(request(base, "POST", "/auth/refresh",
                body = json("refresh_token" to tokens.getString("refresh_token")).toString()))
            vault.save(updated.put("identity", identity))
            send(updated)
        }
    }

    fun logout() {
        check(store.dao.queue().isEmpty())
        try { call("POST", "/auth/logout") } catch (_: LoginRequired) { }
        vault.clear()
        store.put("status", "Signed out")
    }
}

fun reconcile(store: Store, call: (String, String, String?) -> String) {
    val blocked = mutableSetOf<String>()
    for (op in store.dao.queue()) {
        if (op.error != null || op.path in blocked) {
            if (op.path.startsWith("routine-occurrences/")) blocked.add(op.path)
            continue
        }
        try {
            call(if (op.path.endsWith("transactions")) "POST" else "PUT", "/v2/" + op.path, op.body)
            store.dao.remove(op.id)
        } catch (e: ApiFailure) {
            if (e.code >= 500 || e.code in listOf(408, 429)) throw e
            val conflict = e.detail?.takeIf { e.code == 409 && op.path.startsWith("routine-occurrences/") &&
                it.has("revision") && it.has("state") }
            store.dao.update(op.copy(error = "Save rejected (${e.code})", conflict = conflict?.toString()))
            if (op.path.startsWith("routine-occurrences/")) blocked.add(op.path)
        }
    }
    fun get(path: String) = call("GET", "/v2/$path", null)
    val calendar = JSONObject(get("calendar"))
    val today = LocalDate.parse(calendar.getString("today"))
    calendar.optJSONArray("categories")?.let { names ->
        val synced = List(names.length()) { names.getString(it) }
        val pending = store.dao.queue().filter { it.path == "transactions" }.map { JSONObject(it.body).getString("category") }
        store.put("categories", JSONArray((synced + pending).distinctBy { it.lowercase() }).toString())
    }
    calendar.optJSONArray("income_categories")?.let { names ->
        val synced = List(names.length()) { names.getString(it) }
        val pending = store.dao.queue().filter { it.path == "finance/transactions" }
            .map { JSONObject(it.body) }.filter { it.getString("type") == "income" }.map { it.getString("category") }
        store.put("income_categories", JSONArray((synced + pending).distinctBy { it.lowercase() }).toString())
    }
    store.put("zone", calendar.getString("timezone"))
    store.put("accounts", JSONArray(get("accounts")).toString())
    var offset = 0
    val amounts = JSONObject()
    do {
        val batch = JSONArray(get("transactions?start_date=$today&end_date=$today&limit=100&offset=$offset"))
        for (entry in batch.objects()) {
            if (entry.getString("type") == "expense") amounts.put(entry.getString("id"), entry.getLong("amount_kobo"))
        }
        offset += batch.length()
    } while (batch.length() == 100)
    for (day in listOf(today, today.plusDays(1))) {
        val items = JSONObject(get("routines?date=$day")).getJSONArray("items")
        store.merge(day.toString(), items, if (day == today) amounts else null)
    }
}
