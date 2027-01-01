package org.atlas.capture

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject

class MainActivity : CaptureActivity()
class ExpenseActivity : CaptureActivity()

open class CaptureActivity : ComponentActivity() {
    private val app get() = application as Atlas
    private val refresh = object : Runnable {
        override fun run() {
            app.sync()
            window.decorView.postDelayed(this, 60_000L)
        }
    }

    override fun onPause() {
        window.decorView.removeCallbacks(refresh)
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        refresh.run()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) darkColorScheme(
                primary = Color(0xFF61CCF5), surface = Color(0xFF202428), background = Color(0xFF202428)
            ) else lightColorScheme(primary = Color(0xFF006689))) {
                Surface(Modifier.fillMaxSize()) {
                    Column(Modifier.safeDrawingPadding().imePadding().verticalScroll(rememberScrollState())
                        .padding(22.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        val flow = remember { app.store.dao.changes().map { withContext(Dispatchers.IO) { app.store.today() } } }
                        val data by flow.collectAsState(initial = null)
                        val today = data
                        val scope = rememberCoroutineScope()
                        var working by remember { mutableStateOf(false) }
                        var error by remember { mutableStateOf("") }
                        var login by remember { mutableStateOf(false) }
                        fun runAction(block: suspend () -> Unit, after: () -> Unit = {}) {
                            if (working) return
                            working = true
                            error = ""
                            scope.launch {
                                try {
                                    withContext(Dispatchers.IO) { block() }
                                    app.sync()
                                    app.refresh()
                                    after()
                                } catch (e: CancellationException) {
                                    throw e
                                } catch (_: LoginRequired) {
                                    error = "Check your email and password."
                                } catch (_: Exception) {
                                    error = "Could not complete this action. Check the server, account and connection."
                                } finally { working = false }
                            }
                        }
                        if (today == null) CircularProgressIndicator()
                        else if (today.identity == null || today.status == "Signed out" || login) {
                            SignIn(today.identity?.substringBeforeLast('#'), working) { url, email, password ->
                                runAction({ app.network.withLock { app.api.login(url, email, password) } }) { login = false }
                            }
                            if (login) TextButton(onClick = { login = false }) { Text("Back to cached data") }
                        } else if (this@CaptureActivity is ExpenseActivity) {
                            QuickExpense(today, working) { amount, memo, category, account, kind, destination, fee ->
                                runAction({ app.store.purchase(amount, memo, category, account, kind, destination, fee) }) { finish() }
                            }
                            TextButton(onClick = { finish() }) { Text("Cancel") }
                        } else {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("Today", Modifier.weight(1f), style = MaterialTheme.typography.headlineMedium)
                                Button(onClick = { startActivity(Intent(this@CaptureActivity, ExpenseActivity::class.java)) }) {
                                    Text("+ Add")
                                }
                            }
                            Text(today.day + " · " + today.sync, style = MaterialTheme.typography.bodySmall)
                            Row {
                                Text(today.progress, Modifier.weight(1f))
                                Text(today.spending + " spent", fontWeight = FontWeight.SemiBold)
                            }
                            if (today.items.isNotEmpty()) LinearProgressIndicator(
                                progress = { today.items.count { it.completed }.toFloat() / today.items.size },
                                modifier = Modifier.fillMaxWidth())
                            if (today.items.isEmpty()) Text(if (!today.cached) "Sync to load today's schedule."
                                else "Nothing scheduled. Add routines in Atlas on the web.")
                            today.items.groupBy { it.section }.forEach { (section, items) ->
                                Text(section.replaceFirstChar { it.uppercase() }, fontWeight = FontWeight.SemiBold)
                                for (task in items) {
                                    fun change(state: String) = runAction({
                                        app.store.change(today.day, task.id, task.revision, state)
                                    })
                                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                                        Row(Modifier.weight(1f).clickable(enabled = !working) {
                                            change(if (task.completed) "unrecorded" else "completed")
                                        }.heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                                            Checkbox(task.completed, onCheckedChange = null)
                                            Spacer(Modifier.width(12.dp))
                                            Column {
                                                Text(task.name)
                                                val label = listOf(task.due, if (task.pending) "Pending" else "")
                                                    .filter { it.isNotEmpty() }.joinToString(" · ")
                                                if (label.isNotEmpty()) Text(label, style = MaterialTheme.typography.bodySmall)
                                            }
                                        }
                                        if (!task.completed) TextButton(enabled = !working, onClick = {
                                            change(if (task.state == "missed") "unrecorded" else "missed")
                                        }) { Text(if (task.state == "missed") "Missed · Undo" else "Mark missed") }
                                    }
                                }
                            }
                            for (op in today.queue.filter { it.error != null }) {
                                HorizontalDivider()
                                val body = JSONObject(op.body)
                                val name = today.items.find { occurrence(it.id, op.day) == op.path }?.name
                                Text(op.day + " · " + (name ?: if (op.path.endsWith("transactions"))
                                    money(body.getLong("amount_kobo")) else "Routine"))
                                fun resolve(overwrite: Boolean) = runAction({ app.store.resolve(op, overwrite) })
                                if (op.conflict != null) {
                                    val server = JSONObject(op.conflict).getString("state")
                                    val latest = JSONObject(today.queue.last { it.path == op.path }.body).getString("state")
                                    Text("Server $server · Device $latest")
                                    Row {
                                        TextButton({ resolve(false) }) { Text("Keep server") }
                                        TextButton({ resolve(true) }) { Text("Use device") }
                                    }
                                } else TextButton({ resolve(false) }) { Text("${op.error} · Retry") }
                            }
                            HorizontalDivider()
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("Hide widget details", Modifier.weight(1f))
                                Switch(checked = today.privacy, onCheckedChange = { hide ->
                                    runAction({ app.store.put("privacy", hide.toString()) })
                                })
                            }
                            Text("Add Atlas routines and Atlas spending from your home screen’s widget picker.",
                                style = MaterialTheme.typography.bodyMedium)
                            Row {
                                TextButton({ app.sync(immediate = true) }) { Text("Sync now") }
                                TextButton({ login = true }) { Text("Sign in again") }
                                TextButton(enabled = !working && today.queue.isEmpty(), onClick = {
                                    runAction({ app.network.withLock { app.api.logout() } })
                                }) { Text("Sign out") }
                            }
                            if (today.queue.isNotEmpty()) Text("Sync pending changes before signing out or uninstalling.")
                        }
                        if (working) LinearProgressIndicator(Modifier.fillMaxWidth())
                        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
                    }
                }
            }
        }
    }
}

@Composable
private fun SignIn(server: String?, working: Boolean, submit: (String, String, String) -> Unit) {
    var base by remember { mutableStateOf(server ?: if (BuildConfig.DEBUG) "http://127.0.0.1:8097" else "https://atlas-api-theta-five.vercel.app") }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    Text("Atlas", style = MaterialTheme.typography.headlineLarge)
    Text("Connect your device", style = MaterialTheme.typography.titleMedium)
    OutlinedTextField(base, { base = it }, label = { Text("API address") }, singleLine = true,
        readOnly = server != null, modifier = Modifier.fillMaxWidth())
    if (BuildConfig.DEBUG && base.startsWith("http://127.0.0.1"))
        Text("Local preview requires USB port forwarding from your laptop.")
    OutlinedTextField(email, { email = it }, label = { Text("Email or username") },
        singleLine = true, modifier = Modifier.fillMaxWidth())
    OutlinedTextField(password, { password = it }, label = { Text("Password") },
        singleLine = true, visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
    Button(enabled = !working && email.isNotBlank() && password.isNotEmpty(),
        onClick = { submit(base, email, password) }, modifier = Modifier.fillMaxWidth()) { Text("Sign in") }
}

@Composable
private fun QuickExpense(today: Today, working: Boolean, save: (String, String, String, String, String, String?, String) -> Unit) {
    var amount by remember { mutableStateOf("") }
    var description by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("expense") }
    val transfer = kind == "transfer"
    val income = kind == "income"
    val names = if (income) today.incomeCategories else today.categories
    val last = if (income) today.incomeAccount else if (transfer) today.transferAccount else today.account
    var fee by remember { mutableStateOf("") }
    var selected by remember(kind) { mutableStateOf(if (income) today.incomeCategory ?: names.first() else today.category) }
    var custom by remember(kind) { mutableStateOf("") }
    var picking by remember { mutableStateOf(false) }
    val name = selected.ifEmpty { custom.trim() }
    val category = names.find { it.equals(name, ignoreCase = true) } ?: name
    var account by remember(kind, today.accounts) {
        mutableStateOf(today.accounts.find { it.id == last } ?: today.accounts.firstOrNull())
    }
    var expanded by remember { mutableStateOf(false) }
    Text("New $kind", style = MaterialTheme.typography.headlineMedium)
    if (today.incomeCategories.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        listOf("expense", "income", "transfer").forEach { option ->
            FilterChip(kind == option, { kind = option }, { Text(option.replaceFirstChar { it.uppercase() }) })
        }
    }
    val amountFocus = remember { FocusRequester() }
    LaunchedEffect(Unit) { amountFocus.requestFocus() }
    OutlinedTextField(amount, { amount = it }, label = { Text("Amount (₦)") }, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
        isError = amount.isNotBlank() && kobo(amount) == null, modifier = Modifier.fillMaxWidth().focusRequester(amountFocus))
    OutlinedTextField(description, { description = it.take(255) }, singleLine = true,
        label = { Text("Description (optional)") }, modifier = Modifier.fillMaxWidth())
    if (!transfer) Box {
        OutlinedButton({ picking = true }, modifier = Modifier.fillMaxWidth()) {
            Text("Category · " + selected.ifEmpty { "New category" } + "  ▾")
        }
        DropdownMenu(expanded = picking, onDismissRequest = { picking = false }) {
            DropdownMenuItem(text = { Text("+ Add category") }, onClick = { selected = ""; picking = false })
            names.forEach { option ->
                DropdownMenuItem(text = { Text(option) }, onClick = { selected = option; picking = false })
            }
        }
    }
    if (!transfer && selected.isEmpty()) {
        OutlinedTextField(custom, { custom = it.take(50) }, label = { Text("New category") },
            singleLine = true, modifier = Modifier.fillMaxWidth())
    }
    Box {
        OutlinedButton({ expanded = true }, enabled = account != null) {
            Text(account?.let { (if (income) "Receive in " else if (transfer) "From " else "Pay with ") + "${it.name}  ▾" } ?: "Add an account on the web and sync")
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            today.accounts.forEach { option ->
                DropdownMenuItem(text = { Text(option.name) }, onClick = { account = option; expanded = false })
            }
        }
    }
    val targets = today.accounts.filter { it.id != account?.id }
    var destination by remember(targets) { mutableStateOf(targets.find { it.id == today.destination }) }
    var choosing by remember { mutableStateOf(false) }
    if (transfer) {
        Box {
            OutlinedButton({ choosing = true }, enabled = targets.isNotEmpty()) {
                Text(destination?.let { "To ${it.name} ▾" } ?: if (targets.isEmpty()) "Add another account on the web" else "Choose destination ▾")
            }
            DropdownMenu(choosing, { choosing = false }) {
                targets.forEach { option ->
                    DropdownMenuItem(text = { Text(option.name) }, onClick = { destination = option; choosing = false })
                }
            }
        }
        OutlinedTextField(fee, { fee = it }, label = { Text("Transfer fee (₦, optional)") },
            singleLine = true, isError = transferFee(fee) == null, modifier = Modifier.fillMaxWidth(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
    }
    val value = kobo(amount)
    val charge = if (transfer) transferFee(fee) else 0L
    Button(enabled = !working && account != null && value != null && charge != null &&
        value <= 9007199254740991L - charge && (if (transfer) destination != null else category.isNotBlank()),
        onClick = { save(amount, description, category, requireNotNull(account).id, kind, destination?.id, fee) },
        modifier = Modifier.fillMaxWidth()) { Text("Save $kind") }
}
