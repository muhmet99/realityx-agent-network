package com.realityx.app

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

private data class Agent(val id: String, val name: String)
private data class ChatMessage(val text: String, val fromUser: Boolean)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { RealityXApp(this) }
    }
}

private fun requestJson(baseUrl: String, path: String, body: JSONObject? = null, accessToken: String = ""): JSONObject {
    val endpoint = URL(baseUrl.trimEnd('/') + path)
    val connection = (endpoint.openConnection() as HttpURLConnection).apply {
        requestMethod = if (body == null) "GET" else "POST"
        connectTimeout = 12_000
        readTimeout = 50_000
        setRequestProperty("Accept", "application/json")
        if (accessToken.isNotBlank()) setRequestProperty("Authorization", "Bearer $accessToken")
        if (body != null) {
            doOutput = true
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
    }
    try {
        if (body != null) connection.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val response = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
        if (code !in 200..299) {
            val detail = runCatching { JSONObject(response).optString("detail") }.getOrNull()
            throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "خطای سرور ($code)")
        }
        return JSONObject(response)
    } finally {
        connection.disconnect()
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RealityXApp(context: Context) {
    val preferences = remember { context.getSharedPreferences("realityx", Context.MODE_PRIVATE) }
    var apiUrl by remember { mutableStateOf(preferences.getString("api_url", "") ?: "") }
    var accessToken by remember { mutableStateOf(preferences.getString("api_token", "") ?: "") }
    var urlDraft by remember { mutableStateOf(apiUrl) }
    var tokenDraft by remember { mutableStateOf(accessToken) }
    var showSettings by remember { mutableStateOf(apiUrl.isBlank()) }
    var input by remember { mutableStateOf("") }
    var selectedAgent by remember { mutableStateOf("general") }
    var agents by remember { mutableStateOf(listOf(Agent("general", "دستیار عمومی"), Agent("researcher", "پژوهشگر"), Agent("coder", "برنامه‌نویس"))) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("آدرس سرور را در تنظیمات وارد کنید") }
    val scope = rememberCoroutineScope()
    val messages = remember { mutableStateListOf(ChatMessage("سلام! من REALITYX هستم. برای شروع، آدرس سرور را در تنظیمات ثبت کن.", false)) }

    LaunchedEffect(apiUrl, accessToken) {
        if (apiUrl.startsWith("https://")) {
            runCatching {
                withContext(Dispatchers.IO) {
                    val response = requestJson(apiUrl, "/v1/agents", accessToken = accessToken)
                    val array = response.optJSONArray("agents") ?: JSONArray()
                    val loaded = (0 until array.length()).mapNotNull { i ->
                        val item = array.optJSONObject(i) ?: return@mapNotNull null
                        Agent(item.optString("id"), item.optString("name"))
                    }
                    if (loaded.isNotEmpty()) agents = loaded
                }
            }.onSuccess { status = "اتصال به سرور برقرار شد" }
                .onFailure { status = "اتصال برقرار نشد: ${it.message ?: "خطای نامشخص"}" }
        }
    }

    MaterialTheme(colorScheme = darkColorScheme()) {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = {
                        Column {
                            Text("REALITYX")
                            Text(status, style = MaterialTheme.typography.labelSmall)
                        }
                    },
                    actions = {
                        TextButton(onClick = { urlDraft = apiUrl; tokenDraft = accessToken; showSettings = true }) { Text("تنظیمات") }
                    }
                )
            },
            bottomBar = {
                Surface(tonalElevation = 3.dp) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        OutlinedTextField(
                            value = input,
                            onValueChange = { input = it },
                            modifier = Modifier.weight(1f),
                            placeholder = { Text("پیامت را بنویس…") },
                            maxLines = 4,
                            enabled = !busy
                        )
                        Spacer(Modifier.width(8.dp))
                        Button(enabled = !busy && input.isNotBlank(), onClick = {
                            val message = input.trim()
                            input = ""
                            messages.add(ChatMessage(message, true))
                            busy = true
                            scope.launch {
                                try {
                                    val response = withContext(Dispatchers.IO) {
                                        requestJson(
                                            apiUrl,
                                            "/v1/chat",
                                            JSONObject().put("message", message).put("agent_id", selectedAgent).put("language", "fa"),
                                            accessToken
                                        )
                                    }
                                    messages.add(ChatMessage(response.optString("reply", "پاسخ خالی از سرور دریافت شد."), false))
                                    status = "پاسخ از سرور دریافت شد"
                                } catch (error: Exception) {
                                    messages.add(ChatMessage("خطا در ارتباط: ${error.message ?: "سرور در دسترس نیست"}", false))
                                    status = "خطای ارتباط با سرور"
                                } finally {
                                    busy = false
                                }
                            }
                        }) { Text(if (busy) "..." else "ارسال") }
                    }
                }
            }
        ) { padding ->
            Column(Modifier.fillMaxSize().padding(padding).padding(16.dp)) {
                Text("انتخاب ایجنت", style = MaterialTheme.typography.labelLarge)
                Spacer(Modifier.height(6.dp))
                var expanded by remember { mutableStateOf(false) }
                ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = !expanded }) {
                    OutlinedTextField(
                        value = agents.firstOrNull { it.id == selectedAgent }?.name ?: "دستیار عمومی",
                        onValueChange = {},
                        readOnly = true,
                        modifier = Modifier.menuAnchor().fillMaxWidth(),
                        trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) }
                    )
                    ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                        agents.forEach { agent ->
                            DropdownMenuItem(text = { Text(agent.name) }, onClick = {
                                selectedAgent = agent.id
                                expanded = false
                            })
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
                Text("گفتگو", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(8.dp))
                LazyColumn(
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    items(messages) { message ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = if (message.fromUser) Arrangement.End else Arrangement.Start
                        ) {
                            Surface(
                                color = if (message.fromUser) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant,
                                shape = RoundedCornerShape(16.dp),
                                modifier = Modifier.fillMaxWidth(0.88f)
                            ) { Text(message.text, modifier = Modifier.padding(12.dp)) }
                        }
                    }
                }
                if (busy) {
                    Spacer(Modifier.height(8.dp))
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                }
            }
        }

        if (showSettings) {
            AlertDialog(
                onDismissRequest = { showSettings = false },
                title = { Text("اتصال به سرور REALITYX") },
                text = {
                    Column {
                        Text("آدرس HTTPS سرور مستقرشده را وارد کن؛ برای نمونه https://your-service.onrender.com")
                        Spacer(Modifier.height(8.dp))
                        OutlinedTextField(
                            value = urlDraft,
                            onValueChange = { urlDraft = it },
                            label = { Text("آدرس سرور") },
                            singleLine = true
                        )
                        Spacer(Modifier.height(8.dp))
                        OutlinedTextField(
                            value = tokenDraft,
                            onValueChange = { tokenDraft = it },
                            label = { Text("توکن دسترسی (در صورت فعال بودن روی سرور)") },
                            singleLine = true
                        )
                    }
                },
                confirmButton = {
                    TextButton(onClick = {
                        val normalized = urlDraft.trim().trimEnd('/')
                        if (normalized.startsWith("https://")) {
                            apiUrl = normalized
                            accessToken = tokenDraft.trim()
                            preferences.edit().putString("api_url", normalized).putString("api_token", accessToken).apply()
                            showSettings = false
                        } else {
                            status = "آدرس باید با https:// شروع شود"
                        }
                    }) { Text("ذخیره") }
                },
                dismissButton = { TextButton(onClick = { showSettings = false }) { Text("بستن") } }
            )
        }
    }
}
