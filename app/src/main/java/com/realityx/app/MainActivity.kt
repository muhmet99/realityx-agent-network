package com.realityx.app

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

private data class ChatMessage(val text: String, val fromUser: Boolean)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { RealityXApp() }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RealityXApp() {
    var input by remember { mutableStateOf("") }
    var selectedAgent by remember { mutableStateOf("دستیار عمومی") }
    val agents = listOf("دستیار عمومی", "پژوهشگر", "برنامه‌نویس")
    val messages = remember { mutableStateListOf(ChatMessage("سلام! من REALITYX هستم. چطور می‌توانم کمک کنم؟", false)) }

    MaterialTheme(colorScheme = darkColorScheme()) {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = {
                        Column {
                            Text("REALITYX")
                            Text("دستیار هوشمند چندعاملی", style = MaterialTheme.typography.labelSmall)
                        }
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
                            maxLines = 4
                        )
                        Spacer(Modifier.width(8.dp))
                        Button(onClick = {
                            val text = input.trim()
                            if (text.isNotEmpty()) {
                                messages.add(ChatMessage(text, true))
                                messages.add(ChatMessage("پیام ثبت شد. اتصال به سرور هوش مصنوعی در مرحله بعد فعال می‌شود.", false))
                                input = ""
                            }
                        }) { Text("ارسال") }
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
                        value = selectedAgent,
                        onValueChange = {},
                        readOnly = true,
                        modifier = Modifier.menuAnchor().fillMaxWidth(),
                        trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) }
                    )
                    ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                        agents.forEach { agent ->
                            DropdownMenuItem(text = { Text(agent) }, onClick = {
                                selectedAgent = agent
                                expanded = false
                            })
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
                Text("گفتگو", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(8.dp))
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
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
                            ) {
                                Text(message.text, modifier = Modifier.padding(12.dp))
                            }
                        }
                    }
                }
            }
        }
    }
}
