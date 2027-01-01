package org.atlas.capture

import android.app.KeyguardManager
import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.remember
import kotlinx.coroutines.flow.map
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.*
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.*
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.lazy.items
import androidx.glance.layout.*
import androidx.glance.text.*
import androidx.glance.unit.ColorProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.LocalTime

private val ink = ColorProvider(Color(0xFFF1F4F7))
private val muted = ColorProvider(Color(0xFFB8C2CD))
private val blue = ColorProvider(Color(0xFF63CDF5))
private val surface = Color(0xFF202428)
private val taskId = ActionParameters.Key<String>("item")
private val taskDay = ActionParameters.Key<String>("date")
private val version = ActionParameters.Key<Int>("version")
private val desired = ActionParameters.Key<String>("state")

class RoutineReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget = RoutineWidget()
}
class MoneyReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget = MoneyWidget()
}

class ChangeRoutine : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        if (context.getSystemService(KeyguardManager::class.java).isDeviceLocked) return
        val app = context.applicationContext as Atlas
        withContext(Dispatchers.IO) {
            val today = app.store.today()
            if (!today.privacy && today.status != "Signed out") {
                runCatching {
                    app.store.change(requireNotNull(parameters[taskDay]), requireNotNull(parameters[taskId]),
                        requireNotNull(parameters[version]), requireNotNull(parameters[desired]))
                }.onFailure { app.store.put("status", "Refresh Today to check this change") }
                app.sync()
            }
        }
        app.refresh()
    }
}

@Composable
private fun Label(value: String, size: Int = 13, tint: ColorProvider = ink,
                  modifier: GlanceModifier = GlanceModifier) {
    Text(value, modifier = modifier, style = TextStyle(color = tint, fontSize = size.sp), maxLines = 1)
}

@Composable
private fun Frame(content: @Composable ColumnScope.() -> Unit) {
    Column(modifier = GlanceModifier.fillMaxSize().background(surface)
        .cornerRadius(18.dp).padding(12.dp), content = content)
}

@Composable
private fun OpenAtlas() {
    Label("Open Atlas", 16, blue, GlanceModifier.fillMaxSize().clickable(actionStartActivity<MainActivity>()))
}

private suspend fun snapshot(context: Context): Today? = withContext(Dispatchers.IO) {
    val state = (context.applicationContext as Atlas).store.today()
    state.takeIf { it.identity != null && it.status != "Signed out" }
}

@Composable
private fun observe(context: Context, initial: Today?): Today? {
    val stream = remember {
        (context.applicationContext as Atlas).store.dao.changes().map { snapshot(context) }
    }
    return stream.collectAsState(initial).value
}

class RoutineWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Responsive(setOf(DpSize(160.dp, 100.dp), DpSize(230.dp, 180.dp),
        DpSize(260.dp, 280.dp)))

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val initial = snapshot(context)
        val hour = withContext(Dispatchers.IO) {
            LocalTime.now((context.applicationContext as Atlas).store.zone()).hour
        }
        provideContent {
            val today = observe(context, initial)
            Frame {
                if (today == null || today.privacy) OpenAtlas()
                else {
                    val compact = LocalSize.current.height < 180.dp
                    val section = when { hour < 12 -> "morning"; hour < 18 -> "afternoon"; else -> "evening" }
                    val rows = if (compact) today.items.filter { it.section == section || it.section == "anytime" }.ifEmpty {
                        today.items.filterNot { it.completed }.ifEmpty { today.items }
                    } else today.items
                    Label("Today · ${today.progress}", 15, ink,
                        GlanceModifier.fillMaxWidth().clickable(actionStartActivity<MainActivity>()))
                    if (!compact || today.queue.isNotEmpty()) Label(
                        if (compact) today.routineSync else "${today.day} · ${today.routineSync}", 11, muted,
                        GlanceModifier.clickable(actionStartActivity<MainActivity>()))
                    if (rows.isEmpty()) Label(if (today.cached) "No routines due" else "Sync to load routines",
                        13, muted, GlanceModifier.clickable(actionStartActivity<MainActivity>()))
                    else LazyColumn(modifier = GlanceModifier.fillMaxWidth().defaultWeight()) {
                        items(rows) { task ->
                            Column {
                                if (!compact && rows.first { it.section == task.section }.id == task.id)
                                    Label(task.section.replaceFirstChar { it.uppercase() }, 12, blue,
                                        GlanceModifier.padding(top = 6.dp))
                                Row(verticalAlignment = Alignment.CenterVertically,
                                    modifier = GlanceModifier.fillMaxWidth().height(42.dp)
                                        .clickable(actionRunCallback<ChangeRoutine>(actionParametersOf(
                                            taskId to task.id, taskDay to today.day, version to task.revision,
                                            desired to if (task.completed) "unrecorded" else "completed"
                                        )))) {
                                    Label(if (task.completed) "☑ " else "☐ ", 20, if (task.completed) blue else muted)
                                    Label(task.name, 14, if (task.completed) muted else ink, GlanceModifier.defaultWeight())
                                    Label(if (task.pending) "Pending" else if (task.state == "missed") "Missed"
                                          else if (compact) "" else task.due, 12, muted)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

class MoneyWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val initial = snapshot(context)
        provideContent {
            val today = observe(context, initial)
            Frame {
                if (today == null) OpenAtlas()
                else Row(verticalAlignment = Alignment.CenterVertically, modifier = GlanceModifier.fillMaxSize()) {
                    Column(modifier = GlanceModifier.defaultWeight().clickable(actionStartActivity<MainActivity>())) {
                        val compact = LocalSize.current.height < 92.dp
                        if (!compact) Label("Spent today", 12, muted)
                        Label(if (today.privacy) "Hidden" else today.spending, if (compact) 15 else 20)
                        if (!compact || LocalSize.current.height >= 68.dp) Label(today.spendingLabel, 11, muted)
                    }
                    Label("+", 26, blue, GlanceModifier.clickable(actionStartActivity<ExpenseActivity>())
                        .padding(horizontal = 14.dp, vertical = 8.dp))
                }
            }
        }
    }
}
