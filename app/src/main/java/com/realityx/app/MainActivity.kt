package com.realityx.app

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

private enum class MainTab(val title: String, val symbol: String) {
    HOME("خانه", "⌂"), BRANCHES("شعب", "▦"), OPERATIONS("عملیات", "＋"),
    REPORTS("گزارش", "▤"), ACCOUNT("حساب", "◉")
}
private data class BranchUi(val number: Int, val title: String, val subtitle: String)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { MahdyarApp(this) }
    }
}

private fun requestJson(baseUrl: String, path: String, accessToken: String = ""): JSONObject {
    val connection = (URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
        requestMethod = "GET"
        connectTimeout = 12_000
        readTimeout = 15_000
        setRequestProperty("Accept", "application/json")
        if (accessToken.isNotBlank()) setRequestProperty("Authorization", "Bearer $accessToken")
    }
    try {
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val response = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
        if (code !in 200..299) throw IllegalStateException("خطای سرور ($code)")
        return JSONObject(response)
    } finally { connection.disconnect() }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MahdyarApp(context: Context) {
    val prefs = remember { context.getSharedPreferences("mahdyar", Context.MODE_PRIVATE) }
    var apiUrl by remember { mutableStateOf(prefs.getString("api_url", "") ?: "") }
    var token by remember { mutableStateOf(prefs.getString("api_token", "") ?: "") }
    var urlDraft by remember { mutableStateOf(apiUrl) }
    var tokenDraft by remember { mutableStateOf(token) }
    var settingsOpen by remember { mutableStateOf(apiUrl.isBlank()) }
    var selectedTab by remember { mutableStateOf(MainTab.HOME) }
    var serverStatus by remember { mutableStateOf(if (apiUrl.isBlank()) "سرور هنوز تنظیم نشده" else "برای بررسی اتصال لمس کنید") }
    var checking by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val branches = remember { (1..9).map { BranchUi(it, "شعبه $it", "صندوق و گزارش مستقل") } }

    MaterialTheme(colorScheme = darkColorScheme(
        primary = Color(0xFFD8B875), onPrimary = Color(0xFF202014),
        secondary = Color(0xFF72C7B5), background = Color(0xFF0B1220),
        surface = Color(0xFF121D2E), surfaceVariant = Color(0xFF1D2B40),
        onBackground = Color(0xFFF3F5F8), onSurface = Color(0xFFF3F5F8),
        onSurfaceVariant = Color(0xFFB6C2D2), outline = Color(0xFF34445A)
    )) {
        CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
            Scaffold(
                containerColor = MaterialTheme.colorScheme.background,
                topBar = {
                    TopAppBar(
                        title = {
                            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text("مهدیار", fontWeight = FontWeight.Bold)
                                Text("سامانه مدیریت شعب", style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        },
                        actions = {
                            Surface(shape = CircleShape, color = MaterialTheme.colorScheme.surfaceVariant) {
                                Text(if (checking) "…" else "●", modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                                    color = if (serverStatus.contains("برقرار")) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary)
                            }
                            Spacer(Modifier.width(6.dp))
                            TextButton(onClick = { urlDraft = apiUrl; tokenDraft = token; settingsOpen = true }) {
                                Text("⚙ تنظیمات", color = MaterialTheme.colorScheme.primary)
                            }
                        },
                        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background)
                    )
                },
                bottomBar = {
                    NavigationBar(containerColor = MaterialTheme.colorScheme.surface, tonalElevation = 0.dp) {
                        MainTab.values().forEach { tab ->
                            NavigationBarItem(
                                selected = selectedTab == tab,
                                onClick = { selectedTab = tab },
                                icon = { Text(tab.symbol, style = MaterialTheme.typography.titleLarge) },
                                label = { Text(tab.title, style = MaterialTheme.typography.labelSmall) },
                                colors = NavigationBarItemDefaults.colors(
                                    selectedIconColor = MaterialTheme.colorScheme.primary,
                                    selectedTextColor = MaterialTheme.colorScheme.primary,
                                    indicatorColor = MaterialTheme.colorScheme.surfaceVariant,
                                    unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
                                    unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            )
                        }
                    }
                }
            ) { padding ->
                when (selectedTab) {
                    MainTab.HOME -> HomeDashboard(padding, serverStatus, branches,
                        onOpenBranches = { selectedTab = MainTab.BRANCHES },
                        onOpenOperations = { selectedTab = MainTab.OPERATIONS },
                        onCheckConnection = {
                            if (apiUrl.isBlank()) settingsOpen = true else {
                                checking = true
                                scope.launch {
                                    serverStatus = try {
                                        withContext(Dispatchers.IO) { requestJson(apiUrl, "/health", token) }
                                        "اتصال به سرور برقرار است"
                                    } catch (e: Exception) { "اتصال ناموفق؛ تنظیمات سرور را بررسی کنید" }
                                    checking = false
                                }
                            }
                        })
                    MainTab.BRANCHES -> BranchesScreen(padding, branches)
                    MainTab.OPERATIONS -> OperationsScreen(padding)
                    MainTab.REPORTS -> ReportsScreen(padding)
                    MainTab.ACCOUNT -> AccountScreen(padding, serverStatus, apiUrl) {
                        urlDraft = apiUrl; tokenDraft = token; settingsOpen = true
                    }
                }
            }
            if (settingsOpen) {
                AlertDialog(
                    onDismissRequest = { settingsOpen = false },
                    title = { Text("اتصال امن به سرور") },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("آدرس HTTPS سرور مهدیار را وارد کنید. اطلاعات اتصال فقط روی همین دستگاه ذخیره می‌شود.")
                            OutlinedTextField(urlDraft, { urlDraft = it }, label = { Text("آدرس سرور") }, singleLine = true)
                            OutlinedTextField(tokenDraft, { tokenDraft = it }, label = { Text("توکن دسترسی") }, singleLine = true)
                        }
                    },
                    confirmButton = {
                        TextButton(onClick = {
                            val normalized = urlDraft.trim().trimEnd('/')
                            if (normalized.startsWith("https://")) {
                                apiUrl = normalized; token = tokenDraft.trim()
                                prefs.edit().putString("api_url", apiUrl).putString("api_token", token).apply()
                                settingsOpen = false
                                serverStatus = "آدرس ذخیره شد؛ اتصال را بررسی کنید"
                            } else serverStatus = "آدرس باید با https:// شروع شود"
                        }) { Text("ذخیره") }
                    },
                    dismissButton = { TextButton(onClick = { settingsOpen = false }) { Text("انصراف") } }
                )
            }
        }
    }
}

@Composable
private fun HomeDashboard(padding: PaddingValues, serverStatus: String, branches: List<BranchUi>,
    onOpenBranches: () -> Unit, onOpenOperations: () -> Unit, onCheckConnection: () -> Unit) {
    LazyColumn(Modifier.fillMaxSize().padding(padding),
        contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 14.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Text("داشبورد مدیریت", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                Text("نمای کلی عملکرد مجموعه در یک نگاه", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        item {
            Card(shape = RoundedCornerShape(24.dp), colors = CardDefaults.cardColors(containerColor = Color(0xFF24364A))) {
                Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("وضعیت سامانه", color = Color(0xFFB9C9D8), style = MaterialTheme.typography.labelMedium)
                            Text("مهدیار؛ مدیریت یکپارچه ۹ شعبه", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                        }
                        Surface(shape = CircleShape, color = Color(0xFFD8B875).copy(alpha = .16f)) {
                            Text("✦", modifier = Modifier.padding(14.dp), color = Color(0xFFD8B875))
                        }
                    }
                    Text(serverStatus, color = Color(0xFFD7E0E9), style = MaterialTheme.typography.bodySmall)
                    OutlinedButton(onClick = onCheckConnection, modifier = Modifier.fillMaxWidth(),
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = Color(0xFFD8B875))) {
                        Text("بررسی اتصال سرور")
                    }
                }
            }
        }
        item { Text("خلاصه عملکرد", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold) }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MetricCard("تعداد شعب", "۹", "شعبه تعریف‌شده", Modifier.weight(1f))
                MetricCard("فروش امروز", "—", "پس از اتصال داده‌ها", Modifier.weight(1f))
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MetricCard("موجودی صندوق", "—", "مجموع ۹ شعبه", Modifier.weight(1f))
                MetricCard("هزینه امروز", "—", "ثبت و گزارش هزینه", Modifier.weight(1f))
            }
        }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("شعب تحت مدیریت", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                    Text("دسترسی سریع به وضعیت هر شعبه", style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                TextButton(onClick = onOpenBranches) { Text("مشاهده همه") }
            }
        }
        items(branches.take(3)) { BranchCard(it) }
        item { OutlinedButton(onClick = onOpenBranches, modifier = Modifier.fillMaxWidth()) { Text("مشاهده هر ۹ شعبه") } }
        item {
            Text("دسترسی سریع", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                QuickAction("＋", "ثبت عملیات", Modifier.weight(1f), onOpenOperations)
                QuickAction("▤", "گزارش‌ها", Modifier.weight(1f), onOpenOperations)
                QuickAction("▣", "مدیریت صندوق", Modifier.weight(1f), onOpenOperations)
            }
        }
    }
}

@Composable
private fun MetricCard(title: String, value: String, hint: String, modifier: Modifier = Modifier) {
    Card(modifier, shape = RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Text(title, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelMedium)
            Text(value, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
            Text(hint, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun BranchCard(branch: BranchUi) {
    Card(shape = RoundedCornerShape(18.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Row(Modifier.fillMaxWidth().padding(15.dp), verticalAlignment = Alignment.CenterVertically) {
            Surface(shape = RoundedCornerShape(13.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
                Text(branch.number.toString().padStart(2, '0'), modifier = Modifier.padding(horizontal = 13.dp, vertical = 12.dp),
                    color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(branch.title, fontWeight = FontWeight.SemiBold)
                Text(branch.subtitle, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
            Surface(shape = CircleShape, color = MaterialTheme.colorScheme.surfaceVariant) {
                Text("در انتظار اتصال", modifier = Modifier.padding(horizontal = 9.dp, vertical = 6.dp),
                    color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}

@Composable
private fun QuickAction(symbol: String, title: String, modifier: Modifier, onClick: () -> Unit) {
    Card(modifier.clickable(onClick = onClick), shape = RoundedCornerShape(18.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(vertical = 16.dp), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(symbol, color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.headlineSmall)
            Text(title, style = MaterialTheme.typography.labelMedium, maxLines = 1)
        }
    }
}

@Composable
private fun BranchesScreen(padding: PaddingValues, branches: List<BranchUi>) {
    LazyColumn(Modifier.fillMaxSize().padding(padding), contentPadding = PaddingValues(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { ScreenHeading("شعب مجموعه", "مدیریت و مشاهده وضعیت ۹ شعبه") }
        items(branches) { BranchCard(it) }
    }
}

@Composable
private fun OperationsScreen(padding: PaddingValues) {
    Column(Modifier.fillMaxSize().padding(padding).padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        ScreenHeading("عملیات روزانه", "ثبت رویدادهای مالی و اجرایی شعب")
        listOf("ثبت فروش و دریافت وجه", "ثبت هزینه شعبه", "واریز یا برداشت از صندوق", "ثبت خرید و ورود کالا", "ثبت تعمیرات دستگاه").forEach { label ->
            Card(shape = RoundedCornerShape(18.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Row(Modifier.fillMaxWidth().padding(17.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("＋", color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.titleLarge)
                    Spacer(Modifier.width(12.dp))
                    Text(label, fontWeight = FontWeight.Medium)
                    Spacer(Modifier.weight(1f))
                    Text("›", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        Text("فرم‌های ثبت پس از اتصال API و تعیین سطح دسترسی فعال می‌شوند.", color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun ReportsScreen(padding: PaddingValues) {
    Column(Modifier.fillMaxSize().padding(padding).padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        ScreenHeading("گزارش‌های مدیریتی", "گزارش تجمیعی و تفکیکی شعب")
        listOf("گزارش فروش روزانه و ماهانه", "گزارش صندوق و کارت‌خوان", "گزارش هزینه‌ها", "سود و زیان هر شعبه", "مقایسه عملکرد ۹ شعبه").forEach { label ->
            Card(shape = RoundedCornerShape(18.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Text(label, Modifier.fillMaxWidth().padding(18.dp), fontWeight = FontWeight.Medium)
            }
        }
        Text("اعداد گزارش تا زمان اتصال به داده‌های واقعی نمایش داده نمی‌شوند.", color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun AccountScreen(padding: PaddingValues, status: String, apiUrl: String, onSettings: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(padding).padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        ScreenHeading("حساب و تنظیمات", "مدیریت اتصال و ابزارهای سامانه")
        Card(shape = RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("وضعیت اتصال", fontWeight = FontWeight.Bold)
                Text(status, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(if (apiUrl.isBlank()) "آدرس سرور ثبت نشده" else apiUrl, style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Button(onClick = onSettings, modifier = Modifier.fillMaxWidth()) { Text("تنظیم اتصال سرور") }
            }
        }
        Text("نسخه اولیه رابط مدیریتی؛ قابلیت‌های عملیاتی پس از تکمیل APIها فعال می‌شوند.",
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun ScreenHeading(title: String, subtitle: String) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text(title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text(subtitle, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
