package com.realityx.app

import android.content.Context
import android.Manifest
import android.content.pm.PackageManager
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import java.util.Locale
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.graphics.pdf.PdfDocument
import android.text.Layout as AndroidTextLayout
import android.text.StaticLayout
import android.text.TextDirectionHeuristics
import android.text.TextPaint
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import kotlinx.coroutines.delay
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalContext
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
import java.time.LocalDate

private enum class MainTab(val title: String, val symbol: String) {
    HOME("خانه", "⌂"), VOICE("دستیار", "◖"), BRANCHES("شعب", "▦"), OPERATIONS("عملیات", "＋"),
    COMMUNICATIONS("پیام‌ها", "✉"), REPORTS("گزارش", "▤"), ACCOUNT("حساب", "◉")
}
private data class BranchUi(val number: Int, val title: String, val subtitle: String)

private object LocalSnapshotStore {
    private const val PREFS = "mahdyar_local_snapshot"
    private const val KEY_ALIAS = "mahdyar_snapshot_aes_v1"
    private const val IV_KEY = "snapshot_iv"
    private const val DATA_KEY = "snapshot_data"
    private const val SAVED_AT_KEY = "snapshot_saved_at"
    private const val MAX_AGE_MS = 24L * 60L * 60L * 1000L

    private fun secretKey(): javax.crypto.SecretKey {
        val store = java.security.KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = store.getKey(KEY_ALIAS, null) as? javax.crypto.SecretKey
        if (existing != null) return existing
        val generator = javax.crypto.KeyGenerator.getInstance(
            android.security.keystore.KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore"
        )
        generator.init(android.security.keystore.KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or
                android.security.keystore.KeyProperties.PURPOSE_DECRYPT
        ).setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    private fun read(context: Context): JSONObject {
        return try {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val savedAt = prefs.getLong(SAVED_AT_KEY, 0L)
        val age = System.currentTimeMillis() - savedAt
        if (savedAt <= 0L || age < 0L || age > MAX_AGE_MS) {
            prefs.edit().clear().apply()
            return JSONObject()
        }
        val iv = prefs.getString(IV_KEY, null)
        val data = prefs.getString(DATA_KEY, null)
        if (iv.isNullOrBlank() || data.isNullOrBlank()) {
            if (prefs.contains("user") || prefs.contains("branches") || prefs.contains("dashboard")) {
                prefs.edit().clear().apply()
            }
            return JSONObject()
        }
        val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(javax.crypto.Cipher.DECRYPT_MODE, secretKey(),
            javax.crypto.spec.GCMParameterSpec(128, android.util.Base64.decode(iv, android.util.Base64.NO_WRAP)))
        JSONObject(String(
            cipher.doFinal(android.util.Base64.decode(data, android.util.Base64.NO_WRAP)),
            Charsets.UTF_8
        ))
    } catch (_: Exception) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().apply()
        JSONObject()
        }
    }

    fun user(context: Context): JSONObject = read(context).optJSONObject("user") ?: JSONObject()

    fun branches(context: Context): List<BranchUi> = try {
        val array = read(context).optJSONArray("branches") ?: org.json.JSONArray()
        (0 until array.length()).mapNotNull { index ->
            val item = array.optJSONObject(index) ?: return@mapNotNull null
            val id = item.optInt("id")
            val name = item.optString("name")
            if (id !in 1..9 || name.isBlank()) null else BranchUi(id, name, "آخرین اطلاعات ذخیره‌شده")
        }
    } catch (_: Exception) { emptyList() }

    fun dashboard(context: Context): JSONObject = read(context).optJSONObject("dashboard") ?: JSONObject()

    fun save(context: Context, user: JSONObject, branchResponse: JSONObject, dashboard: JSONObject) {
        val snapshot = JSONObject()
            .put("user", user)
            .put("branches", branchResponse.optJSONArray("branches") ?: org.json.JSONArray())
            .put("dashboard", dashboard)
        val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, secretKey())
        val encrypted = cipher.doFinal(snapshot.toString().toByteArray(Charsets.UTF_8))
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putString(IV_KEY, android.util.Base64.encodeToString(cipher.iv, android.util.Base64.NO_WRAP))
            .putString(DATA_KEY, android.util.Base64.encodeToString(encrypted, android.util.Base64.NO_WRAP))
            .putLong(SAVED_AT_KEY, System.currentTimeMillis())
            .apply()
    }

    fun clear(context: Context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().apply()
    }
}
private fun String.normalizedDigits(): String = map { ch ->
    when (ch) {
        in '۰'..'۹' -> '0' + (ch - '۰')
        in '٠'..'٩' -> '0' + (ch - '٠')
        else -> ch
    }
}.joinToString("")

private fun LocalDate.toJalaliLabel(): String {
    val gdm = intArrayOf(0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    var gy = year
    var jy = 0
    if (gy > 1600) { jy = 979; gy -= 1600 } else { gy -= 621 }
    val gy2 = if (monthValue > 2) gy + 1 else gy
    var days = 365 * gy + (gy2 + 3) / 4 - (gy2 + 99) / 100 +
        (gy2 + 399) / 400 - 80 + dayOfMonth + gdm[monthValue - 1]
    jy += 33 * (days / 12053)
    days %= 12053
    jy += 4 * (days / 1461)
    days %= 1461
    if (days > 365) {
        jy += (days - 1) / 365
        days = (days - 1) % 365
    }
    val jm = if (days < 186) 1 + days / 31 else 7 + (days - 186) / 30
    val jd = 1 + if (days < 186) days % 31 else (days - 186) % 30
    return "%04d/%02d/%02d".format(jy, jm, jd).map { ch ->
        if (ch in '0'..'9') '۰' + (ch - '0') else ch
    }.joinToString("")
}

class MainActivity : ComponentActivity() {
    @Volatile
    var lastUserInteractionElapsed: Long = SystemClock.elapsedRealtime()
        private set

    override fun onUserInteraction() {
        super.onUserInteraction()
        lastUserInteractionElapsed = SystemClock.elapsedRealtime()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        lastUserInteractionElapsed = SystemClock.elapsedRealtime()
        setContent { MahdyarApp(this) }
    }
}

private data class PendingStaffMessage(
    val key: String, val branchId: Int, val subject: String, val body: String,
    val createdAt: Long, val status: String = "pending"
)

private object PendingStaffMessageQueue {
    private const val PREFS = "mahdyar_pending_staff_messages"
    private const val KEY_ALIAS = "mahdyar_pending_messages_aes_v1"
    private const val IV = "queue_iv"
    private const val DATA = "queue_data"

    private fun secretKey(): javax.crypto.SecretKey {
        val store = java.security.KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = store.getKey(KEY_ALIAS, null) as? javax.crypto.SecretKey
        if (existing != null) return existing
        val generator = javax.crypto.KeyGenerator.getInstance(
            android.security.keystore.KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore"
        )
        generator.init(android.security.keystore.KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or
                android.security.keystore.KeyProperties.PURPOSE_DECRYPT
        ).setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    @Synchronized
    fun read(context: Context): List<PendingStaffMessage> {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val iv = prefs.getString(IV, null) ?: return emptyList()
        val data = prefs.getString(DATA, null) ?: return emptyList()
        return try {
            val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(javax.crypto.Cipher.DECRYPT_MODE, secretKey(),
                javax.crypto.spec.GCMParameterSpec(128, android.util.Base64.decode(iv, android.util.Base64.NO_WRAP)))
            val array = org.json.JSONArray(String(
                cipher.doFinal(android.util.Base64.decode(data, android.util.Base64.NO_WRAP)), Charsets.UTF_8))
            (0 until array.length()).mapNotNull { i ->
                val row = array.optJSONObject(i) ?: return@mapNotNull null
                val key = row.optString("key")
                val branch = row.optInt("branch_id")
                val subject = row.optString("subject")
                val body = row.optString("body")
                if (key.isBlank() || branch !in 1..9 || subject.isBlank() || body.isBlank()) null
                else PendingStaffMessage(key, branch, subject, body, row.optLong("created_at"),
                    row.optString("status", "pending"))
            }
        } catch (_: Exception) {
            prefs.edit().clear().apply()
            emptyList()
        }
    }

    @Synchronized
    fun write(context: Context, items: List<PendingStaffMessage>) {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (items.isEmpty()) { prefs.edit().clear().apply(); return }
        val array = org.json.JSONArray()
        items.forEach { item ->
            array.put(JSONObject().put("key", item.key).put("branch_id", item.branchId)
                .put("subject", item.subject).put("body", item.body)
                .put("created_at", item.createdAt).put("status", item.status))
        }
        val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, secretKey())
        val encrypted = cipher.doFinal(array.toString().toByteArray(Charsets.UTF_8))
        prefs.edit().putString(IV, android.util.Base64.encodeToString(cipher.iv, android.util.Base64.NO_WRAP))
            .putString(DATA, android.util.Base64.encodeToString(encrypted, android.util.Base64.NO_WRAP)).apply()
    }

    @Synchronized
    fun enqueue(context: Context, item: PendingStaffMessage) {
        val existing = read(context).filterNot { it.key == item.key }
        if (existing.size >= 100) throw IllegalStateException("صف پیام‌های آفلاین پر است؛ ابتدا پیام‌های قبلی را بررسی کنید.")
        write(context, existing + item)
    }

    @Synchronized
    fun remove(context: Context, key: String) {
        write(context, read(context).filterNot { it.key == key })
    }
}

private class ApiHttpException(val statusCode: Int, message: String) : IllegalStateException(message)

private fun syncPendingStaffMessages(context: Context, apiUrl: String, token: String): Pair<Int, List<PendingStaffMessage>> {
    val items = PendingStaffMessageQueue.read(context)
    if (items.isEmpty() || token.isBlank() || !isAllowedApiUrl(apiUrl)) return 0 to items
    var synced = 0
    val remaining = items.toMutableList()
    for (item in items) {
        if (item.status == "conflict") continue
        try {
            apiRequest(apiUrl, "/v1/internal/messages", "POST", token,
                JSONObject().put("branch_id", item.branchId).put("subject", item.subject).put("body", item.body),
                idempotencyKey = item.key)
            remaining.removeAll { it.key == item.key }
            synced++
        } catch (e: ApiHttpException) {
            if (e.statusCode in setOf(401, 408, 429)) break
            if (e.statusCode in 400..499) {
                val index = remaining.indexOfFirst { it.key == item.key }
                if (index >= 0) remaining[index] = item.copy(status = "conflict")
                continue
            }
            break
        } catch (_: Exception) { break }
    }
    PendingStaffMessageQueue.write(context, remaining)
    return synced to remaining
}

private fun apiRequest(baseUrl: String, path: String, method: String = "GET",
    accessToken: String = "", body: JSONObject? = null, idempotencyKey: String? = null): JSONObject {
    val connection = (URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
        requestMethod = method
        connectTimeout = 12_000
        readTimeout = 20_000
        setRequestProperty("Accept", "application/json")
        if (accessToken.isNotBlank()) setRequestProperty("Authorization", "Bearer $accessToken")
        if (!idempotencyKey.isNullOrBlank()) setRequestProperty("Idempotency-Key", idempotencyKey)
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
            val detail = try { JSONObject(response).optString("detail") } catch (_: Exception) { "" }
            throw ApiHttpException(code, detail.ifBlank { "خطای سرور ($code)" })
        }
        return if (response.isBlank()) JSONObject() else JSONObject(response)
    } finally { connection.disconnect() }
}



private fun isAllowedApiUrl(value: String): Boolean {
    return try {
        val uri = Uri.parse(value)
        when (uri.scheme?.lowercase()) {
            "https" -> !uri.host.isNullOrBlank()
            "http" -> uri.host in setOf("127.0.0.1", "localhost") &&
                (uri.port == -1 || uri.port in 1..65535)
            else -> false
        }
    } catch (_: Exception) { false }
}

private object SecureTokenStore {
    private const val KEY_ALIAS = "mahdyar_access_token_v1"
    private const val PREFS = "mahdyar_secure"
    private const val IV_KEY = "token_iv"
    private const val DATA_KEY = "token_data"

    private fun secretKey(): javax.crypto.SecretKey {
        val store = java.security.KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = store.getKey(KEY_ALIAS, null) as? javax.crypto.SecretKey
        if (existing != null) return existing
        val generator = javax.crypto.KeyGenerator.getInstance(
            android.security.keystore.KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore"
        )
        generator.init(android.security.keystore.KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or
                android.security.keystore.KeyProperties.PURPOSE_DECRYPT
        ).setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    fun save(context: Context, token: String) {
        if (token.isBlank()) { clear(context); return }
        val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, secretKey())
        val encrypted = cipher.doFinal(token.toByteArray(Charsets.UTF_8))
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putString(IV_KEY, android.util.Base64.encodeToString(cipher.iv, android.util.Base64.NO_WRAP))
            .putString(DATA_KEY, android.util.Base64.encodeToString(encrypted, android.util.Base64.NO_WRAP))
            .apply()
    }

    fun load(context: Context): String? {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val ivText = prefs.getString(IV_KEY, null) ?: return null
        val dataText = prefs.getString(DATA_KEY, null) ?: return null
        return try {
            val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(javax.crypto.Cipher.DECRYPT_MODE, secretKey(),
                javax.crypto.spec.GCMParameterSpec(128, android.util.Base64.decode(ivText, android.util.Base64.NO_WRAP)))
            String(cipher.doFinal(android.util.Base64.decode(dataText, android.util.Base64.NO_WRAP)), Charsets.UTF_8)
        } catch (_: Exception) {
            clear(context)
            null
        }
    }

    fun clear(context: Context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .remove(IV_KEY).remove(DATA_KEY).apply()
    }
}

private fun createFinancialReportPdf(report: JSONObject, startDate: String, endDate: String, branchFilter: String): ByteArray {
    val lines = mutableListOf(
        "مهدیار | گزارش مالی مدیریتی",
        "بازه گزارش: $startDate تا $endDate",
        if (branchFilter.isBlank()) "محدوده: تمام شعب مجاز" else "شعبه: $branchFilter",
        "",
        "خلاصه مالی",
        "مجموع فروش: ${report.optLong("sales_toman")} تومان",
        "مجموع هزینه: ${report.optLong("expenses_toman")} تومان",
        "نتیجه خالص عملیاتی: ${report.optLong("net_result_toman")} تومان",
        "",
        "روش‌های پرداخت",
        "فروش نقدی: ${report.optLong("cash_sales_toman")} تومان",
        "فروش کارت‌خوان: ${report.optLong("card_sales_toman")} تومان",
        "هزینه نقدی: ${report.optLong("cash_expenses_toman")} تومان",
        "هزینه کارت: ${report.optLong("card_expenses_toman")} تومان",
        "",
        "گردش صندوق",
        "واریز: ${report.optLong("deposits_toman")} تومان",
        "برداشت: ${report.optLong("withdrawals_toman")} تومان",
        "گردش خالص نقدی: ${report.optLong("cash_net_movement_toman")} تومان",
        "",
        "تفکیک شعب"
    )
    val branches = report.optJSONArray("branches")
    if (branches != null) {
        for (i in 0 until branches.length()) {
            val row = branches.optJSONObject(i) ?: continue
            lines += row.optString("branch_name")
            lines += "فروش: ${row.optLong("sales_toman")} تومان | هزینه: ${row.optLong("expenses_toman")} تومان"
            lines += "نتیجه: ${row.optLong("net_result_toman")} تومان"
            lines += ""
        }
    }
    lines += "این گزارش بر اساس اطلاعات ثبت‌شده در سامانه تهیه شده است."
    val paint = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
        textSize = 12f
        color = android.graphics.Color.BLACK
        typeface = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.NORMAL)
    }
    val pageWidth = 595
    val pageHeight = 842
    val margin = 42
    val contentWidth = pageWidth - margin * 2
    val reportText = lines.joinToString("\n")
    val layout = StaticLayout.Builder.obtain(reportText, 0, reportText.length, paint, contentWidth)
        .setAlignment(AndroidTextLayout.Alignment.ALIGN_OPPOSITE)
        .setTextDirection(TextDirectionHeuristics.RTL)
        .setLineSpacing(5f, 1.15f)
        .build()
    val contentHeight = pageHeight - margin * 2
    val pageCount = maxOf(1, (layout.height + contentHeight - 1) / contentHeight)
    val document = PdfDocument()
    try {
        for (pageIndex in 0 until pageCount) {
            val page = document.startPage(PdfDocument.PageInfo.Builder(pageWidth, pageHeight, pageIndex + 1).create())
            page.canvas.drawColor(android.graphics.Color.WHITE)
            page.canvas.save()
            page.canvas.translate(margin.toFloat(), margin.toFloat() - pageIndex * contentHeight)
            page.canvas.clipRect(0, pageIndex * contentHeight, contentWidth, (pageIndex + 1) * contentHeight)
            layout.draw(page.canvas)
            page.canvas.restore()
            val footer = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
                textSize = 9f
                color = android.graphics.Color.DKGRAY
                textAlign = android.graphics.Paint.Align.CENTER
            }
            page.canvas.drawText("MAHDYAR  •  ${pageIndex + 1} / $pageCount",
                pageWidth / 2f, pageHeight - 18f, footer)
            document.finishPage(page)
        }
        val output = java.io.ByteArrayOutputStream()
        document.writeTo(output)
        return output.toByteArray()
    } finally {
        document.close()
    }
}

private fun createReceiptPdf(receipt: JSONObject): ByteArray {
    val order = receipt.optJSONObject("order") ?: JSONObject()
    val lines = mutableListOf(
        "مهدیار | رسید رسمی فروش",
        "",
        "شماره رسید: ${receipt.optString("receipt_number")}",
        "شعبه: ${receipt.optString("branch_name")}",
        "تاریخ صدور: ${receipt.optString("issued_at")}",
        "وضعیت: ${receipt.optString("payment_status")}",
        "",
        "شرح خدمات"
    )
    val orderLines = order.optJSONArray("lines")
    if (orderLines != null) {
        for (i in 0 until orderLines.length()) {
            val item = orderLines.optJSONObject(i) ?: continue
            lines += item.optString("title") + " × " + item.optInt("quantity") +
                " " + item.optString("unit", "خدمت")
            lines += "مبلغ: ${item.optLong("line_total_toman")} تومان"
        }
    }
    lines += ""
    lines += "جمع کل: ${order.optLong("total_toman")} تومان"
    lines += "روش پرداخت: " + when (order.optString("payment_method")) {
        "cash" -> "نقدی"
        "card" -> "کارت‌خوان"
        else -> "ثبت نشده"
    }
    lines += ""
    lines += "از اعتماد شما سپاسگزاریم."
    val content = lines.joinToString("\n")
    val paint = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
        textSize = 14f
        color = android.graphics.Color.BLACK
        typeface = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.NORMAL)
    }
    val width = 595
    val height = 842
    val margin = 44
    val layout = StaticLayout.Builder.obtain(content, 0, content.length, paint, width - margin * 2)
        .setAlignment(AndroidTextLayout.Alignment.ALIGN_OPPOSITE)
        .setTextDirection(TextDirectionHeuristics.RTL)
        .setLineSpacing(6f, 1.15f)
        .build()
    val contentHeight = height - margin * 2
    val pageCount = maxOf(1, (layout.height + contentHeight - 1) / contentHeight)
    val document = PdfDocument()
    try {
        for (pageIndex in 0 until pageCount) {
            val page = document.startPage(PdfDocument.PageInfo.Builder(width, height, pageIndex + 1).create())
            page.canvas.drawColor(android.graphics.Color.WHITE)
            page.canvas.save()
            page.canvas.translate(margin.toFloat(), margin.toFloat() - pageIndex * contentHeight)
            page.canvas.clipRect(0, pageIndex * contentHeight, width - margin * 2,
                (pageIndex + 1) * contentHeight)
            layout.draw(page.canvas)
            page.canvas.restore()
            val footer = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
                textSize = 10f
                color = android.graphics.Color.DKGRAY
                textAlign = android.graphics.Paint.Align.CENTER
            }
            page.canvas.drawText("MAHDYAR • ${receipt.optString("receipt_number")} • ${pageIndex + 1}/$pageCount",
                width / 2f, height - 20f, footer)
            document.finishPage(page)
        }
        val output = java.io.ByteArrayOutputStream()
        document.writeTo(output)
        return output.toByteArray()
    } finally { document.close() }
}

private fun createPayrollPdf(row: JSONObject): ByteArray {
    val lines = listOf(
        "مهدیار | فیش حقوق و دستمزد",
        "",
        "کارمند: ${row.optString("username")}",
        "شعبه: ${row.optString("branch_name")}",
        "دوره حقوق: ${row.optString("period")}",
        "",
        "حقوق پایه: ${row.optLong("monthly_base_toman")} تومان",
        "مزایای ثابت: ${row.optLong("fixed_allowance_toman")} تومان",
        "اضافه‌کاری: ${row.optInt("overtime_minutes")} دقیقه",
        "مبلغ اضافه‌کاری: ${row.optLong("overtime_pay_toman")} تومان",
        "تأخیر: ${row.optInt("late_minutes")} دقیقه",
        "کسر تأخیر: ${row.optLong("late_deduction_toman")} تومان",
        "سایر کسورات: ${row.optLong("manual_deduction_toman")} تومان",
        "",
        "مبلغ خالص قابل پرداخت: ${row.optLong("net_payable_toman")} تومان",
        "وضعیت: " + if (row.optString("status") == "paid") "پرداخت‌شده" else "در انتظار پرداخت",
        "روش پرداخت: " + when (row.optString("payment_method")) { "cash" -> "نقدی"; "card" -> "کارت/بانک"; else -> "ثبت نشده" },
        "",
        "توضیحات: ${row.optString("note")}",
        "",
        "این فیش بر اساس اطلاعات ثبت‌شده در سامانه مهدیار تهیه شده است."
    ).joinToString("\n")
    val paint = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
        textSize = 14f
        color = android.graphics.Color.BLACK
        typeface = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.NORMAL)
    }
    val width = 595
    val height = 842
    val margin = 48
    val layout = StaticLayout.Builder.obtain(lines, 0, lines.length, paint, width - margin * 2)
        .setAlignment(AndroidTextLayout.Alignment.ALIGN_OPPOSITE)
        .setTextDirection(TextDirectionHeuristics.RTL)
        .setLineSpacing(7f, 1.2f)
        .build()
    val document = PdfDocument()
    try {
        val page = document.startPage(PdfDocument.PageInfo.Builder(width, height, 1).create())
        page.canvas.drawColor(android.graphics.Color.WHITE)
        page.canvas.save()
        page.canvas.translate(margin.toFloat(), margin.toFloat())
        layout.draw(page.canvas)
        page.canvas.restore()
        val footer = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
            textSize = 10f
            color = android.graphics.Color.DKGRAY
            textAlign = android.graphics.Paint.Align.CENTER
        }
        page.canvas.drawText("MAHDYAR", width / 2f, height - 22f, footer)
        document.finishPage(page)
        val output = java.io.ByteArrayOutputStream()
        document.writeTo(output)
        return output.toByteArray()
    } finally { document.close() }
}

private fun apiDownload(baseUrl: String, path: String, accessToken: String): ByteArray {
    val connection = (URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
        requestMethod = "GET"
        connectTimeout = 12_000
        readTimeout = 30_000
        setRequestProperty("Accept", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        setRequestProperty("Authorization", "Bearer $accessToken")
    }
    try {
        val code = connection.responseCode
        if (code !in 200..299) {
            val response = connection.errorStream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            val detail = try { JSONObject(response).optString("detail") } catch (_: Exception) { "" }
            throw IllegalStateException(detail.ifBlank { "دریافت فایل ناموفق بود ($code)" })
        }
        return connection.inputStream.use { it.readBytes() }
    } finally { connection.disconnect() }
}

@OptIn(ExperimentalMaterial3Api::class)

@Composable
private fun VoiceAssistantScreen(
    padding: PaddingValues,
    context: Context,
    apiUrl: String,
    token: String,
    branches: List<BranchUi>,
    role: String
) {
    val scope = rememberCoroutineScope()
    var agentOptions by remember { mutableStateOf(listOf("general" to "دستیار عمومی")) }
    var selectedAgentId by remember { mutableStateOf("general") }
    var agentMenuExpanded by remember { mutableStateOf(false) }
    LaunchedEffect(apiUrl, token) {
        if (isAllowedApiUrl(apiUrl) && token.isNotBlank()) {
            try {
                val response = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/agents", accessToken = token)
                }
                val array = response.optJSONArray("agents")
                if (array != null) {
                    val loaded = (0 until array.length()).mapNotNull { index ->
                        val item = array.optJSONObject(index) ?: return@mapNotNull null
                        val id = item.optString("id")
                        val name = item.optString("name")
                        if (id.isBlank() || name.isBlank()) null else id to name
                    }
                    if (loaded.isNotEmpty()) {
                        agentOptions = loaded
                        if (loaded.none { it.first == selectedAgentId }) selectedAgentId = loaded.first().first
                    }
                }
            } catch (_: Exception) { /* Keep the built-in general assistant available. */ }
        }
    }
    var recognizedText by remember { mutableStateOf("") }
    var replyText by remember { mutableStateOf("سلام! برای صحبت با دستیار مهدیار دکمه میکروفون را بزنید.") }
    var status by remember { mutableStateOf("آماده") }
    var listening by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var commandBusy by remember { mutableStateOf(false) }
    var commandPreview by remember { mutableStateOf(JSONObject()) }
    var commandMessage by remember { mutableStateOf("") }
    var tts by remember { mutableStateOf<TextToSpeech?>(null) }
    var speechRecognizer by remember { mutableStateOf<SpeechRecognizer?>(null) }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted && speechRecognizer == null) {
            status = "سرویس تشخیص گفتار روی گوشی در دسترس نیست."
        } else if (granted) {
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fa-IR")
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "fa-IR")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            }
            try {
                speechRecognizer?.startListening(intent)
                status = "در حال شنیدن…"
                listening = true
            } catch (_: Exception) {
                status = "شروع میکروفون ممکن نشد"
            }
        } else {
            status = "برای فرمان صوتی باید اجازه میکروفون بدهید."
        }
    }

    fun previewVoiceCommand() {
        if (recognizedText.isBlank()) return
        val match = Regex("شعبه\\s*([0-9۰-۹]+)").find(recognizedText)
        val requestedBranch = match?.groupValues?.getOrNull(1)?.normalizedDigits()?.toIntOrNull()
        val branchWords = mapOf("یک" to 1, "دو" to 2, "سه" to 3, "چهار" to 4, "پنج" to 5,
            "شش" to 6, "هفت" to 7, "هشت" to 8, "نه" to 9)
        val spokenBranch = branchWords.entries.firstOrNull { recognizedText.contains("شعبه " + it.key) }?.value
        val branchId = requestedBranch ?: spokenBranch ?: if (branches.size == 1) branches.first().number else null
        if (branchId == null || branchId !in 1..9) {
            commandMessage = "شماره شعبه را در فرمان بگویید؛ مثلاً شعبه ۲."
            return
        }
        scope.launch {
            commandBusy = true
            commandMessage = "در حال بررسی فرمان…"
            try {
                commandPreview = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/assistant/commands/preview", "POST", token,
                        JSONObject().put("branch_id", branchId).put("command_text", recognizedText))
                }
                commandMessage = "پیش‌نمایش آماده است؛ تا تأیید شما هیچ تغییری ثبت نمی‌شود."
            } catch (e: Exception) {
                commandPreview = JSONObject()
                commandMessage = e.message ?: "فرمان قابل تبدیل به عملیات امن نیست."
            } finally { commandBusy = false }
        }
    }
    fun confirmVoiceCommand() {
        val id = commandPreview.optInt("id")
        if (id <= 0) return
        scope.launch {
            commandBusy = true
            try {
                val result = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/assistant/commands/$id/confirm", "POST", token, JSONObject())
                }
                commandMessage = "عملیات تأیید و ثبت شد. شماره ثبت: " + result.optInt("result_id")
                commandPreview = JSONObject()
            } catch (e: Exception) { commandMessage = e.message ?: "اجرای فرمان ناموفق بود." }
            finally { commandBusy = false }
        }
    }
    fun cancelVoiceCommand() {
        val id = commandPreview.optInt("id")
        if (id <= 0) return
        scope.launch {
            commandBusy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/assistant/commands/$id/cancel", "POST", token, JSONObject())
                }
                commandPreview = JSONObject()
                commandMessage = "فرمان لغو شد و هیچ عملیاتی انجام نشد."
            } catch (e: Exception) { commandMessage = e.message ?: "لغو فرمان ناموفق بود." }
            finally { commandBusy = false }
        }
    }

    DisposableEffect(context) {
        val engine = TextToSpeech(context) { result ->
            if (result == TextToSpeech.SUCCESS) {
                val languageResult = tts?.setLanguage(Locale("fa", "IR")) ?: TextToSpeech.LANG_NOT_SUPPORTED
                if (languageResult == TextToSpeech.LANG_MISSING_DATA ||
                    languageResult == TextToSpeech.LANG_NOT_SUPPORTED) {
                    status = "صدای فارسی روی گوشی نصب نیست؛ پاسخ متنی همچنان نمایش داده می‌شود."
                }
            }
        }
        tts = engine
        val recognizer = if (SpeechRecognizer.isRecognitionAvailable(context)) {
            SpeechRecognizer.createSpeechRecognizer(context)
        } else null
        speechRecognizer = recognizer
        recognizer?.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) { listening = true; status = "گوش می‌کنم…" }
            override fun onBeginningOfSpeech() { listening = true }
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() { listening = false; status = "در حال پردازش گفتار…" }
            override fun onError(error: Int) {
                listening = false
                status = when (error) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "صدایی تشخیص داده نشد؛ دوباره تلاش کنید."
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "مجوز میکروفون داده نشده است."
                    else -> "تشخیص گفتار ناموفق بود؛ اتصال اینترنت و سرویس گفتار گوشی را بررسی کنید."
                }
            }
            override fun onResults(results: Bundle?) {
                listening = false
                val spoken = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
                if (spoken.isBlank()) {
                    status = "گفتار قابل تشخیص نبود."
                    return
                }
                recognizedText = spoken
                busy = true
                status = "در حال دریافت پاسخ از مهدیار…"
                scope.launch {
                    try {
                        val response = withContext(Dispatchers.IO) {
                            apiRequest(
                                apiUrl, "/v1/chat", "POST", token,
                                JSONObject().put("message", spoken).put("agent_id", selectedAgentId).put("language", "fa")
                            )
                        }
                        val answer = response.optString("reply").ifBlank { "پاسخی دریافت نشد." }
                        replyText = answer
                        status = "پاسخ آماده است"
                        tts?.speak(answer, TextToSpeech.QUEUE_FLUSH, null, "mahdyar_voice_reply")
                    } catch (e: Exception) {
                        replyText = e.message ?: "ارتباط با دستیار برقرار نشد."
                        status = "خطا در دریافت پاسخ"
                    } finally {
                        busy = false
                    }
                }
            }
            override fun onPartialResults(partialResults: Bundle?) {}
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        onDispose {
            recognizer?.cancel()
            recognizer?.destroy()
            engine.stop()
            engine.shutdown()
            speechRecognizer = null
            tts = null
        }
    }

    Column(
        modifier = Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(18.dp)
    ) {
        Text("دستیار صوتی مهدیار", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Box {
            OutlinedButton(onClick = { agentMenuExpanded = true }, enabled = token.isNotBlank()) {
                Text("ایجنت فعال: " + (agentOptions.firstOrNull { it.first == selectedAgentId }?.second ?: "دستیار عمومی"))
            }
            DropdownMenu(expanded = agentMenuExpanded, onDismissRequest = { agentMenuExpanded = false }) {
                agentOptions.forEach { option ->
                    DropdownMenuItem(
                        text = { Text(option.second) },
                        onClick = { selectedAgentId = option.first; agentMenuExpanded = false }
                    )
                }
            }
        }
        Text("فرمان را فارسی بگویید؛ پاسخ دستیار با صدای گوشی پخش می‌شود.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Surface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(24.dp),
            color = MaterialTheme.colorScheme.surface,
            tonalElevation = 2.dp
        ) {
            Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("وضعیت: $status", color = if (listening) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.SemiBold)
                Button(
                    onClick = {
                        if (apiUrl.isBlank() || token.isBlank()) {
                            status = "ابتدا وارد حساب مهدیار شوید."
                        } else if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED && speechRecognizer == null) {
                            status = "سرویس تشخیص گفتار روی گوشی در دسترس نیست."
                        } else if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fa-IR")
                                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "fa-IR")
                                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                            }
                            try {
                                speechRecognizer?.startListening(intent)
                                listening = true
                                status = "در حال شنیدن…"
                            } catch (_: Exception) { status = "شروع میکروفون ممکن نشد" }
                        } else {
                            permissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
                        }
                    },
                    enabled = !busy && !listening && token.isNotBlank(),
                    modifier = Modifier.fillMaxWidth().height(58.dp),
                    shape = RoundedCornerShape(18.dp)
                ) {
                    Text(if (busy) "در حال پردازش…" else if (listening) "در حال شنیدن…" else "🎙 برای صحبت ضربه بزنید")
                }
                OutlinedButton(
                    onClick = { speechRecognizer?.cancel(); tts?.stop(); listening = false; status = "متوقف شد" },
                    enabled = listening || busy,
                    modifier = Modifier.fillMaxWidth()
                ) { Text("توقف") }
            }
        }
        if (recognizedText.isNotBlank()) {
            Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("فرمان شما", fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                    Text(recognizedText)
                    Button(enabled = !commandBusy, onClick = { previewVoiceCommand() },
                        modifier = Modifier.fillMaxWidth()) { Text("پیش‌نمایش عملیات مالی با دستیار") }
                }
            }
        }
        if (commandMessage.isNotBlank()) {
            Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceVariant) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(commandMessage)
                    if (commandPreview.length() > 0) {
                        val intentLabel = if (commandPreview.optString("intent") == "sale") "فروش" else "هزینه"
                        Text("عملیات: $intentLabel • شعبه ${commandPreview.optInt("branch_id")}")
                        Text("مبلغ: ${commandPreview.optLong("amount_toman")} تومان")
                        Text("روش پرداخت: " + if (commandPreview.optString("payment_method") == "cash") "نقدی" else "کارت‌خوان")
                        Text(commandPreview.optString("description"))
                        Text("با تأیید شما سند مالی ایجاد می‌شود.", fontWeight = FontWeight.SemiBold)
                        Button(enabled = !commandBusy, onClick = { confirmVoiceCommand() },
                            modifier = Modifier.fillMaxWidth()) { Text("تأیید و اجرای عملیات") }
                        OutlinedButton(enabled = !commandBusy, onClick = { cancelVoiceCommand() },
                            modifier = Modifier.fillMaxWidth()) { Text("لغو؛ بدون ثبت عملیات") }
                    }
                }
            }
        }
        Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.surface) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("پاسخ مهدیار", fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                Text(replyText)
                TextButton(onClick = { tts?.speak(replyText, TextToSpeech.QUEUE_FLUSH, null, "mahdyar_repeat_reply") },
                    enabled = replyText.isNotBlank()) { Text("پخش دوباره پاسخ") }
            }
        }
        Text(
            "برای استفاده از این بخش، اینترنت، ورود معتبر و تشخیص گفتار فارسی لازم است. فرمان فروش و هزینه پس از پیش‌نمایش، کنترل شعبه و تأیید صریح شما اجرا می‌شود؛ سایر گفت‌وگوها فقط گزارش‌خوان هستند.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}


@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MahdyarApp(context: Context) {
    val prefs = remember { context.getSharedPreferences("mahdyar", Context.MODE_PRIVATE) }
    var apiUrl by remember { mutableStateOf(prefs.getString("api_url", "") ?: "") }
    var token by remember { mutableStateOf(SecureTokenStore.load(context).orEmpty()) }
    var urlDraft by remember { mutableStateOf(apiUrl) }
    var settingsOpen by remember { mutableStateOf(false) }
    var loginOpen by remember { mutableStateOf(false) }
    var showIntro by remember { mutableStateOf(true) }
    var usernameDraft by remember { mutableStateOf("") }
    var passwordDraft by remember { mutableStateOf("") }
    var changePasswordOpen by remember { mutableStateOf(false) }
    var currentPasswordDraft by remember { mutableStateOf("") }
    var newPasswordDraft by remember { mutableStateOf("") }
    var loginBusy by remember { mutableStateOf(false) }
    var loginError by remember { mutableStateOf("") }
    var signedInUser by remember { mutableStateOf(LocalSnapshotStore.user(context)) }
    var selectedTab by remember { mutableStateOf(MainTab.HOME) }
    var serverStatus by remember { mutableStateOf(if (apiUrl.isBlank()) "سرور هنوز تنظیم نشده" else "برای ورود آماده است") }
    var checking by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    // Lock authenticated sessions after 15 minutes without user interaction.
    LaunchedEffect(token, apiUrl) {
        if (token.isNotBlank()) {
            while (true) {
                delay(1_000)
                val activity = context as? MainActivity ?: break
                val inactiveFor = SystemClock.elapsedRealtime() - activity.lastUserInteractionElapsed
                if (inactiveFor >= 15L * 60L * 1_000L) {
                    try {
                        withContext(Dispatchers.IO) {
                            apiRequest(apiUrl, "/v1/auth/logout", "POST", token, JSONObject())
                        }
                    } catch (_: Exception) { /* Local credentials are still cleared on timeout. */ }
                    SecureTokenStore.clear(context)
                    LocalSnapshotStore.clear(context)
                    token = ""
                    signedInUser = JSONObject()
                    passwordDraft = ""
                    loginOpen = apiUrl.isNotBlank()
                    serverStatus = "به دلیل ۱۵ دقیقه عدم فعالیت، نشست قفل شد؛ دوباره وارد شوید."
                    break
                }
            }
        }
    }

    var branches by remember { mutableStateOf(LocalSnapshotStore.branches(context).ifEmpty { (1..9).map { BranchUi(it, "شعبه $it", "در انتظار دریافت از سرور") } }) }
    var dashboardData by remember { mutableStateOf(LocalSnapshotStore.dashboard(context)) }

    LaunchedEffect(apiUrl) {
        if (token.isNotBlank() && isAllowedApiUrl(apiUrl)) {
            try {
                val me = withContext(Dispatchers.IO) { apiRequest(apiUrl, "/v1/auth/me", accessToken = token) }
                signedInUser = me
                if (me.optBoolean("must_change_password")) changePasswordOpen = true
                val loaded = withContext(Dispatchers.IO) {
                    val branchResponse = apiRequest(apiUrl, "/v1/branches", accessToken = token)
                    val dashboardResponse = if (me.optString("role") in setOf("owner", "branch_manager", "accountant"))
                        apiRequest(apiUrl, "/v1/dashboard", accessToken = token) else JSONObject()
                    Pair(branchResponse, dashboardResponse)
                }
                val array = loaded.first.optJSONArray("branches")
                if (array != null) branches = (0 until array.length()).map { index ->
                    val item = array.getJSONObject(index)
                    BranchUi(item.getInt("id"), item.getString("name"), "دریافت‌شده از سرور")
                }
                dashboardData = loaded.second
                LocalSnapshotStore.save(context, me, loaded.first, loaded.second)
                serverStatus = "اتصال برقرار؛ اطلاعات به‌روز شد"
            } catch (_: Exception) {
                // Preserve the local session and last snapshot during temporary network failures.
                if (signedInUser.length() == 0) signedInUser = LocalSnapshotStore.user(context)
                if (branches.all { it.subtitle == "در انتظار دریافت از سرور" }) branches = LocalSnapshotStore.branches(context).ifEmpty { branches }
                if (dashboardData.length() == 0) dashboardData = LocalSnapshotStore.dashboard(context)
                serverStatus = "اتصال برقرار نیست؛ آخرین اطلاعات ذخیره‌شده نمایش داده می‌شود"
                loginOpen = signedInUser.length() == 0 || token.isBlank()
            }
        }
    }

    MaterialTheme(colorScheme = darkColorScheme(
        primary = Color(0xFFD8B875), onPrimary = Color(0xFF202014),
        secondary = Color(0xFF72C7B5), background = Color(0xFF0B1220),
        surface = Color(0xFF121D2E), surfaceVariant = Color(0xFF1D2B40),
        onBackground = Color(0xFFF3F5F8), onSurface = Color(0xFFF3F5F8),
        onSurfaceVariant = Color(0xFFB6C2D2), outline = Color(0xFF34445A)
    )) {
        CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
            if (showIntro) {
                MahdyarIntro(
                    onFinished = {
                        showIntro = false
                        if (apiUrl.isBlank()) settingsOpen = true else if (token.isBlank()) loginOpen = true
                    },
                    onSettings = {
                        showIntro = false
                        urlDraft = apiUrl
                        settingsOpen = true
                    }
                )
            } else {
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
                                val offline = serverStatus.contains("اتصال برقرار نیست") || serverStatus.contains("اتصال ناموفق") || serverStatus.contains("در دسترس نیست")
                                Text(if (checking) "…" else if (offline) "آفلاین" else "●",
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                                    color = if (!offline && serverStatus.contains("برقرار")) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary)
                            }
                            Spacer(Modifier.width(6.dp))
                            TextButton(onClick = { urlDraft = apiUrl; settingsOpen = true }) {
                                Text("⚙ تنظیمات", color = MaterialTheme.colorScheme.primary)
                            }
                        },
                        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background)
                    )
                },
                bottomBar = {
                    NavigationBar(containerColor = MaterialTheme.colorScheme.surface, tonalElevation = 0.dp) {
                        MainTab.values().filter { tab ->
                            when (signedInUser.optString("role")) {
                                "owner", "branch_manager", "accountant" -> true
                                "staff" -> tab in setOf(MainTab.HOME, MainTab.OPERATIONS, MainTab.COMMUNICATIONS, MainTab.ACCOUNT)
                                else -> tab in setOf(MainTab.HOME, MainTab.OPERATIONS, MainTab.COMMUNICATIONS, MainTab.ACCOUNT)
                            }
                        }.forEach { tab ->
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
                    MainTab.HOME -> HomeDashboard(padding, serverStatus, branches, dashboardData, signedInUser.optString("role"),
                        onOpenBranches = { selectedTab = MainTab.BRANCHES },
                        onOpenOperations = { selectedTab = MainTab.OPERATIONS },
                        onCheckConnection = {
                            if (apiUrl.isBlank()) settingsOpen = true else {
                                checking = true
                                scope.launch {
                                    serverStatus = try {
                                        withContext(Dispatchers.IO) { apiRequest(apiUrl, "/health") }
                                        "اتصال به سرور برقرار است"
                                    } catch (e: Exception) { "اتصال ناموفق؛ تنظیمات سرور را بررسی کنید" }
                                    checking = false
                                }
                            }
                        })
                    MainTab.VOICE -> VoiceAssistantScreen(padding, context, apiUrl, token, branches, signedInUser.optString("role"))
                    MainTab.BRANCHES -> BranchesScreen(padding, branches)
                    MainTab.COMMUNICATIONS -> CommunicationsScreen(padding, apiUrl, token, signedInUser.optString("role"), branches)
                    MainTab.OPERATIONS -> OperationsScreen(padding, apiUrl, token, branches, signedInUser.optString("role")) {
                        scope.launch {
                            try {
                                val loaded = withContext(Dispatchers.IO) {
                                    Pair(apiRequest(apiUrl, "/v1/branches", accessToken = token),
                                         if (signedInUser.optString("role") in setOf("owner", "branch_manager", "accountant")) apiRequest(apiUrl, "/v1/dashboard", accessToken = token) else JSONObject())
                                }
                                val array = loaded.first.optJSONArray("branches")
                                if (array != null) branches = (0 until array.length()).map { index ->
                                    val item = array.getJSONObject(index)
                                    BranchUi(item.getInt("id"), item.getString("name"), "دریافت‌شده از سرور")
                                }
                                dashboardData = loaded.second
                                LocalSnapshotStore.save(context, signedInUser, loaded.first, loaded.second)
                            } catch (_: Exception) { serverStatus = "به‌روزرسانی اطلاعات ناموفق بود" }
                        }
                    }
                    MainTab.REPORTS -> ReportsScreen(padding, apiUrl, token)
                    MainTab.ACCOUNT -> AccountScreen(padding, serverStatus, apiUrl, token, signedInUser.optString("role"), branches) {
                        scope.launch {
                            if (token.isNotBlank()) {
                                try { withContext(Dispatchers.IO) { apiRequest(apiUrl, "/v1/auth/logout", "POST", token, JSONObject()) } } catch (_: Exception) {}
                            }
                            SecureTokenStore.clear(context)
                            LocalSnapshotStore.clear(context)
                            token = ""; signedInUser = JSONObject(); loginOpen = apiUrl.isNotBlank(); passwordDraft = ""
                        }
                    }
                }
            }
            if (settingsOpen) {
                AlertDialog(
                    onDismissRequest = { settingsOpen = false },
                    title = { Text("تنظیم آدرس سرور") },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("برای اجرای محلی: http://127.0.0.1:8000 و برای سرور اینترنتی: آدرس HTTPS. HTTP فقط برای localhost مجاز است.")
                            OutlinedTextField(urlDraft, { urlDraft = it }, label = { Text("آدرس سرور (HTTPS یا localhost)") }, singleLine = true)
                        }
                    },
                    confirmButton = {
                        TextButton(onClick = {
                            val normalized = urlDraft.trim().trimEnd('/')
                            if (isAllowedApiUrl(normalized)) {
                                if (normalized != apiUrl) {
                                    SecureTokenStore.clear(context)
                                    LocalSnapshotStore.clear(context)
                                    token = ""; signedInUser = JSONObject()
                                }
                                apiUrl = normalized
                                prefs.edit().putString("api_url", apiUrl).apply()
                                settingsOpen = false
                                loginOpen = true
                                serverStatus = "آدرس ذخیره شد؛ وارد حساب خود شوید"
                            } else serverStatus = "HTTPS معتبر یا http://127.0.0.1 مجاز است"
                        }) { Text("ذخیره") }
                    },
                    dismissButton = { TextButton(onClick = { settingsOpen = false }) { Text("انصراف") } }
                )
            }
            if (loginOpen && apiUrl.isNotBlank() && !changePasswordOpen) {
                AlertDialog(
                    onDismissRequest = { },
                    title = { Text("ورود به مهدیار") },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("با حساب اختصاصی که مالک سامانه برای شما ساخته وارد شوید.")
                            OutlinedTextField(usernameDraft, { usernameDraft = it }, label = { Text("نام کاربری") }, singleLine = true)
                            OutlinedTextField(passwordDraft, { passwordDraft = it }, label = { Text("رمز عبور") },
                                singleLine = true, visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
                            if (loginError.isNotBlank()) Text(loginError, color = MaterialTheme.colorScheme.error)
                        }
                    },
                    confirmButton = {
                        TextButton(enabled = !loginBusy && usernameDraft.isNotBlank() && passwordDraft.isNotBlank(), onClick = {
                            loginBusy = true; loginError = ""
                            scope.launch {
                                try {
                                    val result = withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/auth/login", "POST", body = JSONObject()
                                            .put("username", usernameDraft.trim()).put("password", passwordDraft))
                                    }
                                    val loginUser = result.optJSONObject("user") ?: JSONObject()
                                    token = result.getString("access_token")
                                    SecureTokenStore.save(context, token)
                                    signedInUser = loginUser
                                    loginOpen = false
                                    serverStatus = "ورود موفق؛ اتصال برقرار است"
                                    if (result.optBoolean("must_change_password")) {
                                        changePasswordOpen = true
                                    } else {
                                        val loaded = withContext(Dispatchers.IO) {
                                            val branchResponse = apiRequest(apiUrl, "/v1/branches", accessToken = token)
                                            val dashboardResponse = if (signedInUser.optString("role") in setOf("owner", "branch_manager", "accountant")) apiRequest(apiUrl, "/v1/dashboard", accessToken = token) else JSONObject()
                                            Pair(branchResponse, dashboardResponse)
                                        }
                                        val branchArray = loaded.first.optJSONArray("branches")
                                        if (branchArray != null) {
                                            branches = (0 until branchArray.length()).map { index ->
                                                val item = branchArray.getJSONObject(index)
                                                BranchUi(item.getInt("id"), item.getString("name"), "دریافت‌شده از سرور")
                                            }
                                        }
                                        dashboardData = loaded.second
                                LocalSnapshotStore.save(context, signedInUser, loaded.first, loaded.second)
                                    }
                                    passwordDraft = ""
                                } catch (e: Exception) {
                                    loginError = e.message ?: "ورود ناموفق بود"
                                } finally { loginBusy = false }
                            }
                        }) { Text(if (loginBusy) "در حال ورود…" else "ورود") }
                    },
                    dismissButton = {
                        TextButton(onClick = { urlDraft = apiUrl; settingsOpen = true }) { Text("تنظیم سرور") }
                    }
                )
            }
            if (changePasswordOpen) {
                AlertDialog(
                    onDismissRequest = { },
                    title = { Text("تغییر رمز اولیه") },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("برای امنیت حساب، رمز موقت را با رمزی حداقل ۱۲ کاراکتری جایگزین کنید.")
                            OutlinedTextField(currentPasswordDraft, { currentPasswordDraft = it },
                                label = { Text("رمز فعلی") }, singleLine = true,
                                visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
                            OutlinedTextField(newPasswordDraft, { newPasswordDraft = it },
                                label = { Text("رمز جدید (حداقل ۱۲ کاراکتر)") }, singleLine = true,
                                visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
                            if (loginError.isNotBlank()) Text(loginError, color = MaterialTheme.colorScheme.error)
                        }
                    },
                    confirmButton = {
                        TextButton(enabled = !loginBusy && currentPasswordDraft.isNotBlank() && newPasswordDraft.length >= 12, onClick = {
                            loginBusy = true; loginError = ""
                            scope.launch {
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/auth/change-password", "POST", token,
                                            JSONObject().put("current_password", currentPasswordDraft).put("new_password", newPasswordDraft))
                                    }
                                    SecureTokenStore.clear(context)
                                    LocalSnapshotStore.clear(context)
                                    token = ""; signedInUser = JSONObject(); changePasswordOpen = false
                                    loginOpen = true; currentPasswordDraft = ""; newPasswordDraft = ""
                                    loginError = "رمز تغییر کرد؛ لطفاً دوباره وارد شوید."
                                } catch (e: Exception) { loginError = e.message ?: "تغییر رمز انجام نشد" }
                                finally { loginBusy = false }
                            }
                        }) { Text(if (loginBusy) "در حال ثبت…" else "ثبت رمز جدید") }
                    }
                )
            }
        }
    }
            }
}


@Composable
private fun MahdyarIntro(onFinished: () -> Unit, onSettings: () -> Unit) {
    val reveal = remember { Animatable(0f) }
    LaunchedEffect(Unit) {
        reveal.animateTo(1f, animationSpec = tween(1150, easing = FastOutSlowInEasing))
    }
    val progress = reveal.value
    val gold = Color(0xFFD8B875)
    Box(Modifier.fillMaxSize().background(Color(0xFF080F1C)), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(13.dp)) {
            Canvas(Modifier.size(184.dp).graphicsLayer {
                scaleX = 0.82f + progress * 0.18f
                scaleY = 0.82f + progress * 0.18f
                alpha = progress
            }) {
                val w = size.width
                val h = size.height
                drawCircle(color = gold.copy(alpha = 0.07f), radius = w * 0.47f)
                drawCircle(color = gold.copy(alpha = 0.13f), radius = w * 0.39f, style = Stroke(width = w * 0.012f))
                val arch = Path().apply {
                    moveTo(w * 0.20f, h * 0.72f)
                    lineTo(w * 0.20f, h * 0.47f)
                    cubicTo(w * 0.20f, h * 0.22f, w * 0.80f, h * 0.22f, w * 0.80f, h * 0.47f)
                    lineTo(w * 0.80f, h * 0.72f)
                }
                drawPath(arch, color = gold.copy(alpha = 0.72f), style = Stroke(width = w * 0.018f))
                val mark = Path().apply {
                    moveTo(w * 0.27f, h * 0.58f)
                    cubicTo(w * 0.37f, h * 0.37f, w * 0.43f, h * 0.38f, w * 0.51f, h * 0.55f)
                    cubicTo(w * 0.59f, h * 0.70f, w * 0.68f, h * 0.66f, w * 0.75f, h * 0.43f)
                    cubicTo(w * 0.80f, h * 0.30f, w * 0.87f, h * 0.36f, w * 0.85f, h * 0.54f)
                }
                drawPath(mark, color = gold, style = Stroke(width = w * 0.035f))
                for (row in 0..2) for (column in 0..2) {
                    drawCircle(
                        color = if (row == 1 && column == 1) Color(0xFF72C7B5) else gold,
                        radius = if (row == 1 && column == 1) w * 0.027f else w * 0.016f,
                        center = Offset(w * (0.29f + column * 0.21f), h * (0.16f + row * 0.34f))
                    )
                }
            }
            Text("مهدیار", color = Color(0xFFF4F0E5), style = MaterialTheme.typography.displaySmall,
                fontWeight = FontWeight.Bold, modifier = Modifier.graphicsLayer { alpha = progress })
            Text("مدیریت هوشمند، یکپارچه و مطمئن", color = Color(0xFFB6C2D2),
                style = MaterialTheme.typography.bodyMedium, modifier = Modifier.graphicsLayer { alpha = progress })
            Spacer(Modifier.height(16.dp))
            Box(Modifier.width(54.dp).height(2.dp).background(gold.copy(alpha = 0.7f), RoundedCornerShape(2.dp))
                .graphicsLayer { scaleX = progress })
            Spacer(Modifier.height(10.dp))
            Button(onClick = onFinished, modifier = Modifier.fillMaxWidth(0.72f)) {
                Text("ورود به پنل مهدیار")
            }
            OutlinedButton(onClick = onSettings, modifier = Modifier.fillMaxWidth(0.72f)) {
                Text("تنظیم اتصال سرور")
            }
        }
    }
}

@Composable
private fun HomeDashboard(padding: PaddingValues, serverStatus: String, branches: List<BranchUi>, dashboard: JSONObject, role: String,
    onOpenBranches: () -> Unit, onOpenOperations: () -> Unit, onCheckConnection: () -> Unit) {
    LazyColumn(Modifier.fillMaxSize().padding(padding),
        contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 14.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Text(if (role == "owner") "داشبورد کل مجموعه" else if (role in setOf("branch_manager", "accountant")) "داشبورد مدیریتی شعب" else "میز کار پرسنل",
                    style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                Text(if (role == "owner") "نمای تجمیعی عملکرد ۹ شعبه در یک نگاه" else "ابزارهای روزانه و ارتباط سریع با مدیریت",
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("امروز • ${LocalDate.now().toJalaliLabel()}",
                    color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.SemiBold,
                    style = MaterialTheme.typography.labelLarge)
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
        if (serverStatus.contains("اتصال برقرار نیست") || serverStatus.contains("اتصال ناموفق") ||
            serverStatus.contains("در دسترس نیست") || serverStatus.contains("به‌روزرسانی اطلاعات ناموفق")) {
            item {
                Card(shape = RoundedCornerShape(18.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("حالت مشاهده آفلاین", fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onErrorContainer)
                        Text("آخرین اطلاعات ذخیره‌شده نمایش داده می‌شود. گزارش‌ها و پیام‌های کارکنان در صف امن رمزنگاری‌شده نگهداری و هنگام باز بودن صفحه ارتباطات یا مراجعه مجدد به آن ارسال می‌شوند؛ ثبت عملیات مالی و انبار در حالت آفلاین هنوز پشتیبانی نمی‌شود.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onErrorContainer)
                    }
                }
            }
        }
        if (role in setOf("owner", "branch_manager", "accountant")) {
            item { Text("خلاصه عملکرد", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold) }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    MetricCard("تعداد شعب", dashboard.optInt("branch_count", branches.size).toString(), "شعب مجاز حساب شما", Modifier.weight(1f))
                    MetricCard("فروش امروز", dashboard.optLong("sales_today_toman", 0L).toString(), "تومان؛ داده سرور", Modifier.weight(1f))
                }
            }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    MetricCard("موجودی صندوق", dashboard.optLong("cash_balance_toman", 0L).toString(), "تومان؛ مانده نقدی ثبت‌شده", Modifier.weight(1f))
                    MetricCard("هزینه امروز", dashboard.optLong("expenses_today_toman", 0L).toString(), "تومان؛ داده سرور", Modifier.weight(1f))
                }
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
                Text(branch.subtitle, modifier = Modifier.padding(horizontal = 9.dp, vertical = 6.dp),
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
private fun OperationsScreen(
    padding: PaddingValues,
    apiUrl: String,
    token: String,
    branches: List<BranchUi>,
    role: String,
    onRefresh: () -> Unit
) {
    var branchId by remember { mutableStateOf(branches.firstOrNull()?.number?.toString() ?: "1") }
    var amount by remember { mutableStateOf("") }
    var description by remember { mutableStateOf("") }
    var category by remember { mutableStateOf("عمومی") }
    var paymentMethod by remember { mutableStateOf("cash") }
    var busy by remember { mutableStateOf(false) }
    var resultMessage by remember { mutableStateOf("") }
    var recentTransactions by remember { mutableStateOf(org.json.JSONArray()) }
    var transactionsMessage by remember { mutableStateOf("برای نمایش گردش‌های اخیر شعبه، کمی صبر کنید.") }
    var inventoryMode by remember { mutableStateOf(false) }
    var advancedModule by remember { mutableStateOf(if (role == "warehouse") "purchase" else if (role == "technician") "equipment" else if (role == "staff") "attendance" else "cash") }
    val scope = rememberCoroutineScope()

    LaunchedEffect(branchId, token, role) {
        if (role in setOf("owner", "branch_manager", "accountant") && token.isNotBlank()) {
            val branch = branchId.normalizedDigits().toIntOrNull()
            if (branch != null && branch in 1..9) {
                try {
                    val response = withContext(Dispatchers.IO) {
                        apiRequest(apiUrl, "/v1/transactions?branch_id=" + branch + "&limit=20", accessToken = token)
                    }
                    recentTransactions = response.optJSONArray("transactions") ?: org.json.JSONArray()
                    transactionsMessage = "۲۰ گردش اخیر شعبه"
                } catch (e: Exception) { transactionsMessage = e.message ?: "دریافت گردش‌ها ناموفق بود." }
            }
        }
    }

    fun submit(path: String, payload: JSONObject) {
        if (apiUrl.isBlank() || token.isBlank()) {
            resultMessage = "ابتدا وارد حساب متصل به سرور شوید."
            return
        }
        val branch = branchId.toIntOrNull()
        val value = amount.trim().replace(",", "").toLongOrNull()
        if (branch == null || branch !in 1..9 || value == null || value <= 0) {
            resultMessage = "شماره شعبه و مبلغ معتبر وارد کنید."
            return
        }
        payload.put("branch_id", branch).put("amount_toman", value)
        busy = true
        resultMessage = ""
        scope.launch {
            try {
                withContext(Dispatchers.IO) { apiRequest(apiUrl, path, "POST", token, payload) }
                resultMessage = "عملیات با موفقیت در سرور ثبت شد."
                amount = ""
                description = ""
                onRefresh()
            } catch (e: Exception) {
                resultMessage = e.message ?: "ثبت عملیات ناموفق بود."
            } finally { busy = false }
        }
    }

    Column(Modifier.fillMaxSize().padding(padding).padding(18.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        ScreenHeading("عملیات روزانه", if (role == "staff") "ثبت سفارش با تعرفه مصوب و پیگیری حضور" else "ثبت فروش، هزینه و گردش صندوق")
        if (role in setOf("owner", "branch_manager", "accountant", "warehouse", "technician", "staff")) {
            Text("میزکارهای تخصصی", fontWeight = FontWeight.Bold)
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (role in setOf("owner", "branch_manager", "accountant")) {
                    FilterChip(selected = advancedModule == "cash", onClick = { advancedModule = "cash" }, label = { Text("صندوق و شیفت") })
                }
                if (role in setOf("owner", "branch_manager", "accountant", "warehouse")) {
                    FilterChip(selected = advancedModule == "purchase", onClick = { advancedModule = "purchase" }, label = { Text("خرید و تأمین‌کننده") })
                }
                if (role in setOf("owner", "branch_manager", "technician")) {
                    FilterChip(selected = advancedModule == "equipment", onClick = { advancedModule = "equipment" }, label = { Text("دستگاه و تعمیرات") })
                }
                if (role in setOf("owner", "branch_manager", "staff", "technician", "accountant")) {
                    FilterChip(selected = advancedModule == "attendance", onClick = { advancedModule = "attendance" }, label = { Text("حضور و غیاب") })
                }
                if (role in setOf("owner", "accountant")) {
                    FilterChip(selected = advancedModule == "payroll", onClick = { advancedModule = "payroll" }, label = { Text("حقوق و دستمزد") })
                }
                if (role in setOf("staff", "technician", "branch_manager")) {
                    FilterChip(selected = advancedModule == "my_payroll", onClick = { advancedModule = "my_payroll" }, label = { Text("فیش حقوقی من") })
                }
            }
            when (advancedModule) {
                "cash" -> if (role in setOf("owner", "branch_manager", "accountant")) CashSessionPanel(apiUrl, token, branchId)
                "purchase" -> if (role in setOf("owner", "branch_manager", "accountant", "warehouse")) PurchasingPanel(apiUrl, token, branchId, role)
                "equipment" -> if (role in setOf("owner", "branch_manager", "technician")) EquipmentPanel(apiUrl, token, branchId, role)
                "attendance" -> if (role in setOf("owner", "branch_manager", "staff", "technician", "accountant")) AttendancePanel(apiUrl, token, branchId, role)
                "payroll" -> if (role in setOf("owner", "accountant")) PayrollPanel(apiUrl, token, branchId)
                "my_payroll" -> if (role in setOf("staff", "technician", "branch_manager")) MyPayrollPanel(apiUrl, token, branchId)
            }
        }
        if (role in setOf("owner", "branch_manager", "warehouse")) {
            OutlinedButton(onClick = { inventoryMode = !inventoryMode }, modifier = Modifier.fillMaxWidth()) { Text(if (inventoryMode) "بستن انبار" else "مدیریت موجودی انبار") }
            if (inventoryMode) InventoryPanel(apiUrl, token, branches, role)
        }
        if (role in setOf("owner", "branch_manager", "accountant")) {
        Card(shape = RoundedCornerShape(18.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(branchId, { branchId = it.normalizedDigits().filter(Char::isDigit) },
                    modifier = Modifier.fillMaxWidth(), label = { Text("شماره شعبه (۱ تا ۹)") }, singleLine = true)
                OutlinedTextField(amount, { amount = it.normalizedDigits().filter { ch -> ch.isDigit() || ch == ',' } },
                    modifier = Modifier.fillMaxWidth(), label = { Text("مبلغ به تومان") }, singleLine = true)
                OutlinedTextField(description, { description = it }, modifier = Modifier.fillMaxWidth(),
                    label = { Text("شرح عملیات (اختیاری)") }, maxLines = 2)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = paymentMethod == "cash", onClick = { paymentMethod = "cash" }, label = { Text("نقدی") })
                    FilterChip(selected = paymentMethod == "card", onClick = { paymentMethod = "card" }, label = { Text("کارت‌خوان") })
                }
                Divider()
                if (role in setOf("owner", "branch_manager")) {
                    Text("ثبت فروش مستقیم", fontWeight = FontWeight.Bold)
                    Button(enabled = !busy, onClick = {
                        submit("/v1/sales", JSONObject().put("payment_method", paymentMethod).put("description", description.trim()))
                    }, modifier = Modifier.fillMaxWidth()) { Text(if (busy) "در حال ثبت…" else "ثبت فروش") }
                }
                if (role in setOf("owner", "branch_manager", "accountant")) {
                    Divider()
                    Text("ثبت هزینه", fontWeight = FontWeight.Bold)
                    OutlinedTextField(category, { category = it }, modifier = Modifier.fillMaxWidth(), label = { Text("دسته هزینه") }, singleLine = true)
                    Button(enabled = !busy, onClick = {
                        submit("/v1/expenses", JSONObject().put("payment_method", paymentMethod)
                            .put("category", category.trim()).put("description", description.trim()))
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت هزینه") }
                    Divider()
                    Text("تزریق سرمایه و برداشت مالک", fontWeight = FontWeight.Bold)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(enabled = !busy, onClick = {
                            submit("/v1/cash-movements", JSONObject().put("movement_type", "deposit").put("description", description.trim()))
                        }, modifier = Modifier.weight(1f)) { Text("تزریق وجه به صندوق") }
                        OutlinedButton(enabled = !busy, onClick = {
                            submit("/v1/cash-movements", JSONObject().put("movement_type", "withdrawal").put("description", description.trim()))
                        }, modifier = Modifier.weight(1f)) { Text("برداشت مالک") }
                    }
                }
                if (resultMessage.isNotBlank()) Text(resultMessage, color = if (resultMessage.contains("موفقیت")) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.error)
            }
        }
        }
        if (role in setOf("staff", "warehouse", "technician")) {
            if (branches.size > 1) {
                Text("شعبه کاری", fontWeight = FontWeight.SemiBold)
                Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    branches.forEach { branch ->
                        FilterChip(selected = branchId == branch.number.toString(),
                            onClick = { branchId = branch.number.toString() }, label = { Text(branch.title) })
                    }
                }
            } else {
                Text("شعبه مجاز: " + (branches.firstOrNull()?.title ?: branchId))
            }
        }
        if (role in setOf("owner", "branch_manager", "accountant", "staff")) {
            SalesOrdersPanel(apiUrl, token, branchId, role)
        }
        if (role in setOf("owner", "branch_manager", "accountant")) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("گردش‌های مالی اخیر", fontWeight = FontWeight.Bold)
                    Text(transactionsMessage, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (recentTransactions.length() == 0) Text("تراکنشی برای نمایش وجود ندارد.")
                    for (i in 0 until recentTransactions.length()) {
                        val item = recentTransactions.optJSONObject(i) ?: continue
                        val type = when (item.optString("type")) {
                            "sale" -> "فروش"
                            "expense" -> "هزینه"
                            "deposit" -> "واریز"
                            "withdrawal" -> "برداشت"
                            else -> item.optString("type")
                        }
                        Text(type + " • " + item.optLong("amount_toman").toString() + " تومان",
                            fontWeight = FontWeight.SemiBold)
                        Text(item.optString("description") + " • " +
                            if (item.optString("payment_method") == "card") "کارت‌خوان" else if (item.optString("payment_method") == "cash") "نقدی" else "",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Divider()
                    }
                }
            }
        }
        Text("ثبت عملیات نیازمند ورود معتبر و مجوز همان شعبه در سرور است.",
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}




@Composable
private fun SalesOrdersPanel(apiUrl: String, token: String, branchText: String, role: String) {
    val context = LocalContext.current
    var services by remember { mutableStateOf(org.json.JSONArray()) }
    var orders by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedService by remember { mutableStateOf(-1) }
    var quantity by remember { mutableStateOf("1") }
    var manualTitle by remember { mutableStateOf("") }
    var manualPrice by remember { mutableStateOf("") }
    var description by remember { mutableStateOf("") }
    var serviceTitle by remember { mutableStateOf("") }
    var serviceUnit by remember { mutableStateOf("خدمت") }
    var servicePrice by remember { mutableStateOf("") }
    var editingServiceId by remember { mutableStateOf(-1) }
    var payment by remember { mutableStateOf("cash") }
    var editingOrderId by remember { mutableStateOf(-1) }
    var receiptLabel by remember { mutableStateOf("") }
    var receiptText by remember { mutableStateOf("") }
    var receiptData by remember { mutableStateOf(JSONObject()) }
    var pendingReceiptPdf by remember { mutableStateOf<ByteArray?>(null) }
    var message by remember { mutableStateOf("فهرست تعرفه‌ها و سفارش‌ها را دریافت کنید.") }
    val saveReceiptPdf = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/pdf")
    ) { uri ->
        if (uri != null) {
            try {
                pendingReceiptPdf?.let { bytes ->
                    context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    message = "رسید رسمی PDF ذخیره شد."
                }
            } catch (e: Exception) { message = e.message ?: "ذخیره رسید PDF ناموفق بود." }
        } else message = "ذخیره رسید لغو شد."
    }
    var busy by remember { mutableStateOf(false) }
    val lines = remember { mutableStateListOf<JSONObject>() }
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()

    fun refresh() {
        if (branch == null || branch !in 1..9 || token.isBlank()) {
            message = "ابتدا شعبه و اتصال معتبر را انتخاب کنید."; return
        }
        scope.launch {
            busy = true
            try {
                val pair = withContext(Dispatchers.IO) {
                    val catalog = apiRequest(apiUrl, "/v1/services?branch_id=" + branch,
                        accessToken = token).optJSONArray("services") ?: org.json.JSONArray()
                    val recent = apiRequest(apiUrl, "/v1/orders?branch_id=" + branch + "&limit=40",
                        accessToken = token).optJSONArray("orders") ?: org.json.JSONArray()
                    catalog to recent
                }
                services = pair.first
                orders = pair.second
                if (selectedService < 0 && services.length() > 0) selectedService = services.optJSONObject(0)?.optInt("id") ?: -1
                message = "اطلاعات سفارش‌ها به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "دریافت سفارش‌ها ناموفق بود." }
            finally { busy = false }
        }
    }

    fun addLine() {
        val qty = quantity.normalizedDigits().toIntOrNull()
        if (qty == null || qty <= 0) { message = "تعداد معتبر وارد کنید."; return }
        val service = (0 until services.length()).mapNotNull { services.optJSONObject(it) }
            .firstOrNull { it.optInt("id") == selectedService }
        if (role == "staff" && service == null) {
            message = "برای ثبت سفارش، ابتدا مدیر باید تعرفه مصوب شعبه را تعریف کند."; return
        }
        val line = if (service != null) {
            JSONObject().put("service_id", service.optInt("id")).put("quantity", qty)
        } else {
            val price = manualPrice.normalizedDigits().filter(Char::isDigit).toLongOrNull()
            if (manualTitle.trim().length < 2 || price == null || price < 0) {
                message = "عنوان و قیمت خدمت دستی را کامل کنید."; return
            }
            JSONObject().put("title", manualTitle.trim()).put("unit_price_toman", price).put("quantity", qty)
        }
        lines.add(line)
        message = "ردیف به سفارش اضافه شد."
    }

    fun createOrder() {
        if (branch == null || lines.isEmpty()) { message = "حداقل یک ردیف به سفارش اضافه کنید."; return }
        val payloadLines = org.json.JSONArray()
        lines.forEach { payloadLines.put(it) }
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    val payload = JSONObject().put("branch_id", branch)
                        .put("description", description.trim()).put("lines", payloadLines)
                    if (editingOrderId > 0) {
                        apiRequest(apiUrl, "/v1/orders/" + editingOrderId, "PUT", token, payload)
                    } else {
                        apiRequest(apiUrl, "/v1/orders", "POST", token, payload)
                    }
                }
                lines.clear()
                description = ""
                val wasEditing = editingOrderId > 0
                editingOrderId = -1
                message = if (wasEditing) "پیش‌نویس سفارش اصلاح شد." else "سفارش با وضعیت پیش‌نویس ثبت شد."
                refresh()
            } catch (e: Exception) { message = e.message ?: "ثبت سفارش ناموفق بود." }
            finally { busy = false }
        }
    }

    fun changeOrder(id: Int, status: String) {
        scope.launch {
            busy = true
            try {
                val payload = JSONObject().put("status", status)
                if (status == "completed") payload.put("payment_method", payment)
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/orders/" + id, "PATCH", token, payload)
                }
                message = when (status) {
                    "completed" -> "سفارش تکمیل و فروش در حسابداری ثبت شد."
                    "confirmed" -> "سفارش تأیید شد."
                    else -> "سفارش لغو شد."
                }
                refresh()
            } catch (e: Exception) { message = e.message ?: "تغییر وضعیت سفارش ناموفق بود." }
            finally { busy = false }
        }
    }

    LaunchedEffect(branchText, token) { refresh() }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Text("فروش و سفارش‌ها", fontWeight = FontWeight.Bold)
            Text("سفارش ابتدا پیش‌نویس می‌شود؛ با تکمیل و تعیین روش پرداخت، فروش و سند حسابداری ثبت خواهد شد.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (role == "accountant") {
                Text("دسترسی حسابدار: مشاهده سفارش‌ها، بررسی اسناد و مدیریت تعرفه‌ها؛ ثبت سفارش جدید توسط مدیر یا کارمند انجام می‌شود.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (services.length() > 0) {
                Text("تعرفه خدمات", fontWeight = FontWeight.SemiBold)
                for (i in 0 until services.length()) {
                    val item = services.optJSONObject(i) ?: continue
                    val id = item.optInt("id")
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedButton(enabled = !busy, onClick = { selectedService = id },
                            modifier = Modifier.weight(1f)) {
                            Text((if (selectedService == id) "✓ " else "") + item.optString("title") +
                                " • " + item.optLong("price_toman") + " تومان / " + item.optString("unit"))
                        }
                        if (role in setOf("owner", "branch_manager", "accountant") &&
                            (!item.isNull("branch_id") || role == "owner")) {
                            TextButton(enabled = !busy, onClick = {
                                selectedService = id
                                editingServiceId = id
                                serviceTitle = item.optString("title")
                                serviceUnit = item.optString("unit", "خدمت")
                                servicePrice = item.optString("price_toman")
                            }) { Text("ویرایش") }
                        }
                    }
                }
            } else if (role in setOf("owner", "branch_manager")) {
                Text("هنوز تعرفه‌ای ثبت نشده؛ مدیر می‌تواند خدمت را دستی وارد کند.")
                OutlinedTextField(manualTitle, { manualTitle = it }, label = { Text("عنوان خدمت") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(manualPrice, { manualPrice = it.normalizedDigits() },
                    label = { Text("قیمت واحد (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            } else if (role == "accountant") {
                Text("هنوز تعرفه‌ای برای این شعبه ثبت نشده است؛ از فرم مدیریت تعرفه در پایین استفاده کنید.")
            } else {
                Text("هنوز تعرفه مصوبی برای این شعبه ثبت نشده است. برای تعریف تعرفه با مدیر تماس بگیرید.",
                    color = MaterialTheme.colorScheme.error)
            }
            if (role != "accountant") {
            OutlinedTextField(quantity, { quantity = it.normalizedDigits().filter(Char::isDigit) },
                label = { Text("تعداد") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Button(enabled = !busy, onClick = { addLine() }, modifier = Modifier.fillMaxWidth()) {
                Text("افزودن ردیف به سفارش")
            }
            if (lines.isNotEmpty()) {
                Text("ردیف‌های سفارش: " + lines.size)
                lines.forEachIndexed { index, line ->
                    Text("${index + 1}. " + (line.optString("title").ifBlank { "خدمت تعرفه‌ای #" + line.optInt("service_id") }) +
                        " • تعداد " + line.optInt("quantity"))
                }
                OutlinedButton(enabled = !busy, onClick = { lines.clear() }, modifier = Modifier.fillMaxWidth()) {
                    Text("پاک‌کردن ردیف‌ها")
                }
            }
            OutlinedTextField(description, { description = it }, label = { Text("شرح سفارش (اختیاری)") },
                modifier = Modifier.fillMaxWidth(), maxLines = 2)
            Button(enabled = !busy && lines.isNotEmpty(), onClick = { createOrder() },
                modifier = Modifier.fillMaxWidth()) {
                Text(if (editingOrderId > 0) "ذخیره اصلاحات سفارش" else "ثبت سفارش پیش‌نویس")
            }
            if (editingOrderId > 0) {
                OutlinedButton(enabled = !busy, onClick = {
                    editingOrderId = -1; lines.clear(); description = ""
                }, modifier = Modifier.fillMaxWidth()) { Text("انصراف از ویرایش") }
            }
            }
            if (role in setOf("owner", "branch_manager", "accountant")) {
                Divider()
                Text(if (editingServiceId > 0) "ویرایش تعرفه انتخاب‌شده" else "افزودن تعرفه جدید", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(serviceTitle, { serviceTitle = it }, label = { Text("نام خدمت") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(serviceUnit, { serviceUnit = it }, label = { Text("واحد (برگ، عدد، صفحه و...)") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(servicePrice, { servicePrice = it.normalizedDigits() },
                    label = { Text("قیمت به تومان") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Button(enabled = !busy, onClick = {
                    val price = servicePrice.filter(Char::isDigit).toLongOrNull()
                    if (serviceTitle.trim().length < 2 || serviceUnit.trim().isBlank() || price == null) {
                        message = "نام، واحد و قیمت تعرفه را کامل وارد کنید."
                    } else scope.launch {
                        busy = true
                        try {
                            withContext(Dispatchers.IO) {
                                val payload = JSONObject().put("title", serviceTitle.trim())
                                    .put("unit", serviceUnit.trim()).put("price_toman", price).put("is_active", true)
                                if (editingServiceId > 0) {
                                    apiRequest(apiUrl, "/v1/services/" + editingServiceId, "PUT", token, payload)
                                } else {
                                    payload.put("branch_id", branch)
                                    apiRequest(apiUrl, "/v1/services", "POST", token, payload)
                                }
                            }
                            message = if (editingServiceId > 0) "تعرفه ویرایش شد؛ سفارش‌های قبلی با قیمت ثبت‌شده خود باقی می‌مانند." else "تعرفه جدید ثبت شد."
                            editingServiceId = -1
                            serviceTitle = ""; serviceUnit = "خدمت"; servicePrice = ""; refresh()
                        } catch (e: Exception) { message = e.message ?: "ثبت تعرفه ناموفق بود." }
                        finally { busy = false }
                    }
                }, modifier = Modifier.fillMaxWidth()) {
                    Text(if (editingServiceId > 0) "ذخیره تغییر تعرفه" else "ثبت تعرفه شعبه")
                }
                if (editingServiceId > 0) {
                    OutlinedButton(enabled = !busy, onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/services/" + editingServiceId, "PUT", token,
                                        JSONObject().put("title", serviceTitle.trim())
                                            .put("unit", serviceUnit.trim()).put("price_toman", servicePrice.normalizedDigits()
                                                .filter(Char::isDigit).toLongOrNull() ?: 0L)
                                            .put("is_active", false))
                                }
                                message = "تعرفه غیرفعال شد و سفارش‌های قبلی حفظ شدند."
                                editingServiceId = -1; selectedService = -1
                                serviceTitle = ""; serviceUnit = "خدمت"; servicePrice = ""; refresh()
                            } catch (e: Exception) { message = e.message ?: "غیرفعال‌سازی تعرفه ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("غیرفعال‌سازی تعرفه") }
                    OutlinedButton(enabled = !busy, onClick = {
                        editingServiceId = -1; serviceTitle = ""; serviceUnit = "خدمت"; servicePrice = ""
                    }, modifier = Modifier.fillMaxWidth()) { Text("انصراف از ویرایش تعرفه") }
                }
            }
            Divider()
            Text("سفارش‌های اخیر", fontWeight = FontWeight.SemiBold)
            for (i in 0 until orders.length()) {
                val order = orders.optJSONObject(i) ?: continue
                val id = order.optInt("id")
                val status = when (order.optString("status")) {
                    "draft" -> "پیش‌نویس"
                    "confirmed" -> "تأییدشده"
                    "completed" -> "تکمیل‌شده"
                    "cancelled" -> "لغوشده"
                    else -> order.optString("status")
                }
                Text("سفارش #$id • $status • ${order.optLong("total_toman")} تومان",
                    fontWeight = FontWeight.SemiBold)
                val orderLines = order.optJSONArray("lines") ?: org.json.JSONArray()
                for (j in 0 until orderLines.length()) {
                    val line = orderLines.optJSONObject(j) ?: continue
                    Text(line.optString("title") + " × " + line.optInt("quantity") +
                        " • " + line.optLong("line_total_toman") + " تومان",
                        style = MaterialTheme.typography.bodySmall)
                }
                if (order.optString("status") == "draft" &&
                    role in setOf("owner", "branch_manager", "staff")) {
                    OutlinedButton(enabled = !busy, onClick = {
                        lines.clear()
                        for (j in 0 until orderLines.length()) {
                            val line = orderLines.optJSONObject(j) ?: continue
                            val draftLine = JSONObject().put("title", line.optString("title"))
                                .put("quantity", line.optInt("quantity"))
                            if (!line.isNull("service_id")) {
                                draftLine.put("service_id", line.optInt("service_id"))
                            } else {
                                draftLine.put("unit_price_toman", line.optLong("unit_price_toman"))
                            }
                            lines.add(draftLine)
                        }
                        description = order.optString("description")
                        editingOrderId = id
                        message = "سفارش برای ویرایش در فرم بالا بارگذاری شد."
                    }, modifier = Modifier.fillMaxWidth()) { Text("ویرایش پیش‌نویس") }
                }
                if (order.optString("status") in setOf("draft", "confirmed")) {
                    if (role in setOf("owner", "branch_manager", "accountant", "staff")) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            if (order.optString("status") == "draft" &&
                                role in setOf("owner", "branch_manager", "accountant")) {
                                OutlinedButton(enabled = !busy, onClick = { changeOrder(id, "confirmed") },
                                    modifier = Modifier.weight(1f)) { Text("تأیید") }
                            }
                            FilterChip(selected = payment == "cash", onClick = { payment = "cash" }, label = { Text("نقدی") })
                            FilterChip(selected = payment == "card", onClick = { payment = "card" }, label = { Text("کارت‌خوان") })
                            Button(enabled = !busy, onClick = { changeOrder(id, "completed") },
                                modifier = Modifier.weight(1f)) { Text("تکمیل و ثبت فروش") }
                        }
                    }
                    OutlinedButton(enabled = !busy, onClick = { changeOrder(id, "cancelled") },
                        modifier = Modifier.fillMaxWidth()) { Text("لغو سفارش") }
                }
                if (order.optString("status") == "completed") {
                    OutlinedButton(enabled = !busy, onClick = {
                        scope.launch {
                            try {
                                val receipt = withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/orders/" + id + "/receipt", accessToken = token)
                                }
                                val orderData = receipt.optJSONObject("order") ?: JSONObject()
                                receiptData = receipt
                                val receiptLines = orderData.optJSONArray("lines") ?: org.json.JSONArray()
                                val receiptBuilder = StringBuilder()
                                receiptBuilder.append("مهدیار • رسید فروش\n")
                                    .append("شماره: ").append(receipt.optString("receipt_number")).append("\n")
                                    .append("شعبه: ").append(receipt.optString("branch_name")).append("\n")
                                    .append("وضعیت: ").append(receipt.optString("payment_status")).append("\n")
                                for (lineIndex in 0 until receiptLines.length()) {
                                    val receiptLine = receiptLines.optJSONObject(lineIndex) ?: continue
                                    receiptBuilder.append(receiptLine.optString("title")).append(" × ")
                                        .append(receiptLine.optInt("quantity")).append(" = ")
                                        .append(receiptLine.optLong("line_total_toman")).append(" تومان\n")
                                }
                                receiptBuilder.append("جمع کل: ").append(orderData.optLong("total_toman")).append(" تومان")
                                receiptText = receiptBuilder.toString()
                                receiptLabel = "رسید ${receipt.optString("receipt_number")} • " +
                                    receipt.optString("branch_name") + " • " + receipt.optString("payment_status")
                            } catch (e: Exception) { message = e.message ?: "دریافت رسید ناموفق بود." }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("نمایش شماره رسید") }
                }
                Divider()
            }
            if (receiptLabel.isNotBlank()) {
                Text(receiptLabel, fontWeight = FontWeight.SemiBold)
                OutlinedButton(enabled = !busy, onClick = {
                    try {
                        pendingReceiptPdf = createReceiptPdf(receiptData)
                        saveReceiptPdf.launch("Mahdyar-Receipt-${receiptData.optString("receipt_number")}.pdf")
                    } catch (e: Exception) { message = e.message ?: "ساخت رسید PDF ناموفق بود." }
                }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره رسید رسمی PDF") }
                OutlinedButton(onClick = {
                    val sendIntent = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
                        type = "text/plain"
                        putExtra(android.content.Intent.EXTRA_TEXT, receiptText)
                    }
                    context.startActivity(android.content.Intent.createChooser(sendIntent, "اشتراک رسید مهدیار"))
                }, modifier = Modifier.fillMaxWidth()) { Text("اشتراک رسید") }
            }
            OutlinedButton(enabled = !busy, onClick = { refresh() }, modifier = Modifier.fillMaxWidth()) {
                Text("به‌روزرسانی سفارش‌ها")
            }
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun CashSessionPanel(apiUrl: String, token: String, branchText: String) {
    var opening by remember { mutableStateOf("") }
    var counted by remember { mutableStateOf("") }
    var sessions by remember { mutableStateOf(org.json.JSONArray()) }
    var message by remember { mutableStateOf("برای مشاهده وضعیت صندوق، دریافت اطلاعات را بزنید.") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()
    fun refresh() {
        if (branch == null || branch !in 1..9) { message = "شماره شعبه معتبر نیست."; return }
        scope.launch {
            busy = true
            try {
                sessions = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/cash-sessions?branch_id=" + branch, accessToken = token)
                        .optJSONArray("sessions") ?: org.json.JSONArray()
                }
                message = "سوابق صندوق به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "دریافت سوابق ناموفق بود." }
            finally { busy = false }
        }
    }
    LaunchedEffect(branchText, token) { refresh() }
    val openSession = (0 until sessions.length()).mapNotNull { sessions.optJSONObject(it) }
        .firstOrNull { it.optString("status") == "open" }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("کنترل صندوق و تحویل شیفت", fontWeight = FontWeight.Bold)
            Text("شعبه " + branchText, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (openSession == null) {
                OutlinedTextField(opening, { opening = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("موجودی شمارش‌شده ابتدای شیفت (تومان)") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                Button(enabled = !busy && (opening.toLongOrNull() ?: -1) >= 0 && branch != null,
                    onClick = {
                        scope.launch {
                            busy = true
                            try {
                                val opened = withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/cash-sessions/open", "POST", token,
                                        JSONObject().put("branch_id", branch).put("opening_balance_toman", opening.toLong()))
                                }
                                val adjustment = opened.optLong("opening_adjustment_toman")
                                val adjustmentType = opened.optString("opening_adjustment_type")
                                message = when (adjustmentType) {
                                    "overage" -> "شیفت باز شد؛ مازاد افتتاحیه " + adjustment + " تومان به درآمد مازاد صندوق ثبت شد."
                                    "shortage" -> "شیفت باز شد؛ کسری افتتاحیه " + kotlin.math.abs(adjustment) + " تومان به‌عنوان کسری صندوق ثبت شد."
                                    "opening_capital" -> "شیفت باز شد؛ سرمایه افتتاحیه " + adjustment + " تومان ثبت شد."
                                    "opening_shortage" -> "شیفت باز شد؛ کسری افتتاحیه " + kotlin.math.abs(adjustment) + " تومان ثبت شد."
                                    else -> "شیفت صندوق باز شد."
                                }
                                opening = ""; refresh()
                            } catch (e: Exception) { message = e.message ?: "بازکردن صندوق ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("شروع شیفت و ثبت موجودی اول دوره") }
            } else {
                Text("شیفت باز شماره " + openSession.optInt("id"), color = MaterialTheme.colorScheme.secondary,
                    fontWeight = FontWeight.SemiBold)
                Text("موجودی اول دوره: " + openSession.optLong("opening_balance_toman") + " تومان")
                OutlinedTextField(counted, { counted = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("موجودی واقعی پایان شیفت (تومان)") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                Button(enabled = !busy && (counted.toLongOrNull() ?: -1) >= 0,
                    onClick = {
                        scope.launch {
                            busy = true
                            try {
                                val result = withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/cash-sessions/" + openSession.optInt("id") + "/close",
                                        "POST", token, JSONObject().put("counted_balance_toman", counted.toLong()))
                                }
                                message = "شیفت بسته شد. موجودی مورد انتظار: " +
                                    result.optLong("expected_balance_toman") + "، مغایرت: " +
                                    result.optLong("discrepancy_toman") + " تومان."
                                counted = ""; refresh()
                            } catch (e: Exception) { message = e.message ?: "بستن شیفت ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("بستن شیفت و ثبت مغایرت") }
            }
            OutlinedButton(onClick = { refresh() }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text("به‌روزرسانی سوابق صندوق")
            }
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
            for (i in 0 until sessions.length()) {
                val item = sessions.optJSONObject(i) ?: continue
                Text("شیفت " + item.optInt("id") + " • " +
                    (if (item.optString("status") == "open") "باز" else "بسته") +
                    " • اختلاف: " + item.optLong("discrepancy_toman") + " تومان")
            }
        }
    }
}

@Composable
private fun PurchasingPanel(apiUrl: String, token: String, branchText: String, role: String) {
    var suppliers by remember { mutableStateOf(org.json.JSONArray()) }
    var purchases by remember { mutableStateOf(org.json.JSONArray()) }
    var duePurchases by remember { mutableStateOf(org.json.JSONArray()) }
    var supplierName by remember { mutableStateOf("") }
    var supplierPhone by remember { mutableStateOf("") }
    var selectedSupplier by remember { mutableStateOf("") }
    var supplierBalance by remember { mutableStateOf(JSONObject()) }
    var supplierPayments by remember { mutableStateOf(org.json.JSONArray()) }
    var supplierPaymentAmount by remember { mutableStateOf("") }
    var supplierPaymentMethod by remember { mutableStateOf("cash") }
    var itemName by remember { mutableStateOf("") }
    var quantity by remember { mutableStateOf("1") }
    var unit by remember { mutableStateOf("بسته") }
    var unitCost by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    var purchaseDueDate by remember { mutableStateOf(LocalDate.now().plusDays(7).toString()) }
    var purchaseDueNote by remember { mutableStateOf("") }
    var selectedPurchaseId by remember { mutableStateOf(-1) }
    var purchaseDetail by remember { mutableStateOf(JSONObject()) }
    var purchaseReturns by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedReturnLineId by remember { mutableStateOf(-1) }
    var returnQuantity by remember { mutableStateOf("1") }
    var returnReason by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("خریدها و تأمین‌کنندگان شعبه را مدیریت کنید.") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()
    fun loadPurchaseReturnDetails(purchaseId: Int) {
        scope.launch {
            try {
                val pair = withContext(Dispatchers.IO) {
                    val detail = apiRequest(apiUrl, "/v1/purchases/" + purchaseId, accessToken = token)
                    val returns = apiRequest(apiUrl, "/v1/purchases/" + purchaseId + "/returns",
                        accessToken = token).optJSONArray("returns") ?: org.json.JSONArray()
                    detail to returns
                }
                purchaseDetail = pair.first
                purchaseReturns = pair.second
                selectedPurchaseId = purchaseId
                val lines = purchaseDetail.optJSONArray("lines") ?: org.json.JSONArray()
                if (selectedReturnLineId < 0 && lines.length() > 0)
                    selectedReturnLineId = lines.optJSONObject(0)?.optInt("id") ?: -1
                message = "جزئیات خرید و مرجوعی دریافت شد."
            } catch (e: Exception) { message = e.message ?: "دریافت جزئیات مرجوعی ناموفق بود." }
        }
    }
    fun refresh() {
        if (branch == null || branch !in 1..9) return
        scope.launch {
            busy = true
            try {
                val result = withContext(Dispatchers.IO) {
                    val supplierRows = apiRequest(apiUrl, "/v1/suppliers", accessToken = token)
                    val purchaseRows = apiRequest(apiUrl, "/v1/purchases?branch_id=" + branch, accessToken = token)
                    val dueRows = apiRequest(apiUrl, "/v1/purchases/due?branch_id=" + branch, accessToken = token)
                    Triple(supplierRows, purchaseRows, dueRows)
                }
                suppliers = result.first.optJSONArray("suppliers") ?: org.json.JSONArray()
                purchases = result.second.optJSONArray("purchases") ?: org.json.JSONArray()
                duePurchases = result.third.optJSONArray("due_purchases") ?: org.json.JSONArray()
                if (selectedSupplier.isBlank() && suppliers.length() > 0)
                    selectedSupplier = suppliers.optJSONObject(0)?.optString("id").orEmpty()
                message = "فهرست خرید و تأمین‌کنندگان به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "دریافت خریدها ناموفق بود." }
            finally { busy = false }
        }
    }
    LaunchedEffect(branchText, token) { refresh() }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("تأمین‌کنندگان و سفارش خرید", fontWeight = FontWeight.Bold)
            OutlinedTextField(supplierName, { supplierName = it }, label = { Text("نام تأمین‌کننده جدید") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(supplierPhone, { supplierPhone = it.normalizedDigits() }, label = { Text("تلفن تأمین‌کننده") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedButton(enabled = !busy && supplierName.trim().length >= 2, onClick = {
                scope.launch {
                    busy = true
                    try {
                        withContext(Dispatchers.IO) {
                            apiRequest(apiUrl, "/v1/suppliers", "POST", token,
                                JSONObject().put("name", supplierName.trim()).put("phone", supplierPhone.trim()))
                        }
                        supplierName = ""; supplierPhone = ""; message = "تأمین‌کننده ثبت شد."; refresh()
                    } catch (e: Exception) { message = e.message ?: "ثبت تأمین‌کننده ناموفق بود." }
                    finally { busy = false }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text("ثبت تأمین‌کننده") }
            if (suppliers.length() > 0) {
                Text("تأمین‌کننده سفارش")
                for (i in 0 until suppliers.length()) {
                    val supplier = suppliers.optJSONObject(i) ?: continue
                    FilterChip(selected = selectedSupplier == supplier.optString("id"),
                        onClick = { selectedSupplier = supplier.optString("id") },
                        label = { Text(supplier.optString("name")) })
                }
            }
            if (selectedSupplier.isNotBlank()) {
                Text("مانده بدهی و تسویه تأمین‌کننده", fontWeight = FontWeight.SemiBold)
                OutlinedButton(enabled = !busy, onClick = {
                    scope.launch {
                        try {
                            supplierBalance = withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/suppliers/" + selectedSupplier + "/balance?branch_id=" + branch, accessToken = token)
                            }
                        } catch (e: Exception) { message = e.message ?: "دریافت مانده ناموفق بود." }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("محاسبه مانده بدهی") }
                if (supplierBalance.optInt("supplier_id") == selectedSupplier.toIntOrNull()) {
                    MetricCard("مانده بدهی", supplierBalance.optLong("balance_due_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    if (supplierBalance.optLong("supplier_credit_toman") > 0) {
                        MetricCard("اعتبار نزد تأمین‌کننده", supplierBalance.optLong("supplier_credit_toman").toString(),
                            "تومان؛ ناشی از مرجوعی/بستانکاری", Modifier.fillMaxWidth())
                    }
                }
                OutlinedButton(enabled = !busy, onClick = {
                    scope.launch {
                        try {
                            supplierPayments = withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/suppliers/" + selectedSupplier + "/payments?branch_id=" + branch,
                                    accessToken = token).optJSONArray("payments") ?: org.json.JSONArray()
                            }
                        } catch (e: Exception) { message = e.message ?: "دریافت سوابق تسویه ناموفق بود." }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("نمایش سوابق تسویه") }
                for (i in 0 until supplierPayments.length()) {
                    val payment = supplierPayments.optJSONObject(i) ?: continue
                    Text(payment.optLong("amount_toman").toString() + " تومان • " +
                        if (payment.optString("payment_method") == "cash") "نقدی" else "بانکی")
                    Text(payment.optString("created_at"), style = MaterialTheme.typography.bodySmall)
                    Divider()
                }
                OutlinedTextField(supplierPaymentAmount, { supplierPaymentAmount = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("مبلغ تسویه (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = supplierPaymentMethod == "cash", onClick = { supplierPaymentMethod = "cash" }, label = { Text("نقدی") })
                    FilterChip(selected = supplierPaymentMethod == "card", onClick = { supplierPaymentMethod = "card" }, label = { Text("بانکی") })
                }
                Button(enabled = !busy && (supplierPaymentAmount.toLongOrNull() ?: 0L) > 0 && branch != null,
                    onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/suppliers/" + selectedSupplier + "/payments", "POST", token,
                                        JSONObject().put("branch_id", branch).put("amount_toman", supplierPaymentAmount.toLong())
                                            .put("payment_method", supplierPaymentMethod).put("memo", "تسویه از اپ مهدیار"))
                                }
                                supplierPaymentAmount = ""
                                supplierBalance = withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/suppliers/" + selectedSupplier + "/balance?branch_id=" + branch, accessToken = token)
                                }
                                message = "تسویه ثبت و در دفتر حسابداری درج شد."
                            } catch (e: Exception) { message = e.message ?: "ثبت تسویه ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت تسویه تأمین‌کننده") }
            }
            Divider()
            OutlinedTextField(itemName, { itemName = it }, label = { Text("نام کالا") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(quantity, { quantity = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("تعداد") }, modifier = Modifier.weight(1f), singleLine = true)
                OutlinedTextField(unit, { unit = it }, label = { Text("واحد") },
                    modifier = Modifier.weight(1f), singleLine = true)
            }
            OutlinedTextField(unitCost, { unitCost = it.normalizedDigits().filter(Char::isDigit) },
                label = { Text("قیمت واحد (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(notes, { notes = it }, label = { Text("توضیحات سفارش") },
                modifier = Modifier.fillMaxWidth(), maxLines = 2)
            OutlinedTextField(purchaseDueDate, { purchaseDueDate = it.normalizedDigits() },
                label = { Text("سررسید پرداخت (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(purchaseDueNote, { purchaseDueNote = it },
                label = { Text("یادداشت سررسید") }, modifier = Modifier.fillMaxWidth(), maxLines = 2)
            Button(enabled = !busy && selectedSupplier.toIntOrNull() != null &&
                itemName.trim().length >= 2 && (quantity.toIntOrNull() ?: 0) > 0 &&
                (unitCost.toLongOrNull() ?: -1) >= 0 && branch != null &&
                runCatching { LocalDate.parse(purchaseDueDate); true }.getOrDefault(false),
                onClick = {
                    scope.launch {
                        busy = true
                        try {
                            val lines = org.json.JSONArray().put(JSONObject()
                                .put("item_name", itemName.trim()).put("unit", unit.trim().ifBlank { "عدد" })
                                .put("quantity", quantity.toInt()).put("unit_cost_toman", unitCost.toLong()))
                            withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/purchases", "POST", token,
                                    JSONObject().put("branch_id", branch).put("supplier_id", selectedSupplier.toInt())
                                        .put("notes", notes.trim()).put("due_date", purchaseDueDate)
                                        .put("due_note", purchaseDueNote.trim()).put("lines", lines))
                            }
                            itemName = ""; quantity = "1"; unitCost = ""; notes = ""; purchaseDueNote = ""
                            message = "سفارش خرید و سررسید پرداخت ثبت شد؛ پس از تحویل، آن را وارد انبار کنید."; refresh()
                        } catch (e: Exception) { message = e.message ?: "ثبت سفارش ناموفق بود." }
                        finally { busy = false }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("ثبت سفارش خرید") }
            if (duePurchases.length() > 0) {
                Text("سررسیدهای پرداخت نزدیک و عقب‌افتاده", color = MaterialTheme.colorScheme.error,
                    fontWeight = FontWeight.Bold)
                for (i in 0 until duePurchases.length()) {
                    val due = duePurchases.optJSONObject(i) ?: continue
                    Text("خرید #" + due.optInt("purchase_id") + " • " + due.optString("supplier_name") +
                        " • " + due.optString("due_date") +
                        (if (due.optBoolean("overdue")) " • سررسید گذشته" else " • نزدیک سررسید") +
                        " • مبلغ فاکتور " + due.optLong("total_toman") + " تومان")
                }
                Divider()
            }
            Text("سوابق خرید شعبه", fontWeight = FontWeight.Bold)
            for (i in 0 until purchases.length()) {
                val purchase = purchases.optJSONObject(i) ?: continue
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("سفارش " + purchase.optInt("id") + " • " + purchase.optString("supplier_name"))
                        Text(purchase.optLong("total_toman").toString() + " تومان • " + purchase.optString("status") +
                            (if (purchase.optString("due_date").isNotBlank()) " • سررسید: " + purchase.optString("due_date") else ""),
                            style = MaterialTheme.typography.bodySmall)
                    }
                    if (purchase.optString("status") == "received" && role in setOf("owner", "branch_manager", "warehouse")) {
                        TextButton(enabled = !busy, onClick = {
                            selectedReturnLineId = -1
                            loadPurchaseReturnDetails(purchase.optInt("id"))
                        }) { Text("جزئیات/مرجوعی") }
                    }
                    if (purchase.optString("status") == "draft") {
                        TextButton(enabled = !busy, onClick = {
                            scope.launch {
                                busy = true
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/purchases/" + purchase.optInt("id") + "/receive",
                                            "POST", token, JSONObject())
                                    }
                                    message = "خرید دریافت شد و موجودی انبار افزایش یافت."; refresh()
                                } catch (e: Exception) { message = e.message ?: "دریافت خرید ناموفق بود." }
                                finally { busy = false }
                            }
                        }) { Text("دریافت") }
                    }
                }
                Divider()
            }

            if (selectedPurchaseId > 0 && purchaseDetail.length() > 0) {
                Divider()
                Text("مرجوعی خرید شماره $selectedPurchaseId", fontWeight = FontWeight.Bold)
                val purchaseLines = purchaseDetail.optJSONArray("lines") ?: org.json.JSONArray()
                for (i in 0 until purchaseLines.length()) {
                    val line = purchaseLines.optJSONObject(i) ?: continue
                    val lineId = line.optInt("id")
                    var alreadyReturned = 0
                    for (r in 0 until purchaseReturns.length()) {
                        val ret = purchaseReturns.optJSONObject(r) ?: continue
                        val retLines = ret.optJSONArray("lines") ?: org.json.JSONArray()
                        for (j in 0 until retLines.length()) {
                            val retLine = retLines.optJSONObject(j) ?: continue
                            if (retLine.optInt("purchase_line_id") == lineId)
                                alreadyReturned += retLine.optInt("quantity")
                        }
                    }
                    val remaining = line.optInt("quantity") - alreadyReturned
                    OutlinedButton(enabled = remaining > 0 && !busy, onClick = {
                        selectedReturnLineId = lineId
                        returnQuantity = "1"
                    }, modifier = Modifier.fillMaxWidth()) {
                        Text((if (selectedReturnLineId == lineId) "✓ " else "") +
                            line.optString("item_name") + " • خرید " + line.optInt("quantity") +
                            " • مرجوع‌شده " + alreadyReturned + " • مانده " + remaining)
                    }
                }
                OutlinedTextField(returnQuantity, { returnQuantity = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("تعداد مرجوعی ردیف انتخاب‌شده") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(returnReason, { returnReason = it },
                    label = { Text("علت مرجوعی") }, modifier = Modifier.fillMaxWidth(), maxLines = 2)
                Button(enabled = !busy && selectedReturnLineId > 0 && (returnQuantity.toIntOrNull() ?: 0) > 0,
                    onClick = {
                        scope.launch {
                            busy = true
                            try {
                                val payload = JSONObject().put("reason", returnReason.trim())
                                    .put("lines", org.json.JSONArray().put(JSONObject()
                                        .put("purchase_line_id", selectedReturnLineId)
                                        .put("quantity", returnQuantity.toInt())))
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/purchases/" + selectedPurchaseId + "/returns",
                                        "POST", token, payload)
                                }
                                returnReason = ""; returnQuantity = "1"
                                message = "مرجوعی ثبت شد؛ موجودی و بدهی تأمین‌کننده اصلاح شدند."
                                loadPurchaseReturnDetails(selectedPurchaseId)
                                refresh()
                            } catch (e: Exception) { message = e.message ?: "ثبت مرجوعی ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت مرجوعی انتخاب‌شده") }
            }
            OutlinedButton(onClick = { refresh() }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text("به‌روزرسانی خریدها")
            }
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun EquipmentPanel(apiUrl: String, token: String, branchText: String, role: String) {
    var devices by remember { mutableStateOf(org.json.JSONArray()) }
    var deviceName by remember { mutableStateOf("") }
    var deviceModel by remember { mutableStateOf("") }
    var serial by remember { mutableStateOf("") }
    var issue by remember { mutableStateOf("") }
    var selectedDevice by remember { mutableStateOf("") }
    var repairs by remember { mutableStateOf(org.json.JSONArray()) }
    var inventoryParts by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedPartId by remember { mutableStateOf(-1) }
    var partQuantity by remember { mutableStateOf("1") }
    var partReturnQuantity by remember { mutableStateOf("1") }
    var maintenancePlan by remember { mutableStateOf(JSONObject()) }
    var maintenanceRecords by remember { mutableStateOf(org.json.JSONArray()) }
    var maintenanceDueList by remember { mutableStateOf(org.json.JSONArray()) }
    var maintenanceInterval by remember { mutableStateOf("90") }
    var maintenanceDueDate by remember { mutableStateOf(LocalDate.now().plusDays(90).toString()) }
    var maintenanceInstructions by remember { mutableStateOf("") }
    var maintenanceNotes by remember { mutableStateOf("") }
    var selectedRepair by remember { mutableStateOf("") }
    var repairStatus by remember { mutableStateOf("in_progress") }
    var repairCost by remember { mutableStateOf("0") }
    var repairPaymentMethod by remember { mutableStateOf("cash") }
    var technicianNotes by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("دستگاه‌ها، خرابی‌ها و تعمیرات شعبه را پیگیری کنید.") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()
    fun loadRepairs(deviceId: String) {
        if (deviceId.toIntOrNull() == null) return
        scope.launch {
            try {
                repairs = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/devices/" + deviceId + "/repairs", accessToken = token)
                        .optJSONArray("repairs") ?: org.json.JSONArray()
                }
                val openRepair = (0 until repairs.length()).mapNotNull { repairs.optJSONObject(it) }
                    .firstOrNull { it.optString("status") in setOf("open", "in_progress") }
                selectedRepair = openRepair?.optString("id").orEmpty()
                if (openRepair != null) {
                    repairStatus = openRepair.optString("status")
                    repairCost = openRepair.optString("cost_toman", "0")
                    technicianNotes = openRepair.optString("technician_notes")
                }
            } catch (e: Exception) { message = e.message ?: "دریافت سوابق تعمیر ناموفق بود." }
        }
    }
    fun loadMaintenance(deviceId: String) {
        if (deviceId.toIntOrNull() == null) return
        scope.launch {
            try {
                val data = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/devices/" + deviceId + "/maintenance", accessToken = token)
                }
                maintenancePlan = data.optJSONObject("plan") ?: JSONObject()
                maintenanceRecords = data.optJSONArray("records") ?: org.json.JSONArray()
                if (maintenancePlan.length() > 0) {
                    maintenanceInterval = maintenancePlan.optString("interval_days", "90")
                    maintenanceDueDate = maintenancePlan.optString("next_due_date", maintenanceDueDate)
                    maintenanceInstructions = maintenancePlan.optString("instructions")
                }
            } catch (e: Exception) { message = e.message ?: "دریافت برنامه سرویس ناموفق بود." }
        }
    }
    fun refresh() {
        if (branch == null || branch !in 1..9) return
        scope.launch {
            busy = true
            try {
                val result = withContext(Dispatchers.IO) {
                    val deviceRows = apiRequest(apiUrl, "/v1/devices?branch_id=" + branch,
                        accessToken = token).optJSONArray("devices") ?: org.json.JSONArray()
                    val dueRows = apiRequest(apiUrl, "/v1/maintenance/due?branch_id=" + branch,
                        accessToken = token).optJSONArray("plans") ?: org.json.JSONArray()
                    val partsRows = apiRequest(apiUrl, "/v1/inventory?branch_id=" + branch,
                        accessToken = token).optJSONArray("items") ?: org.json.JSONArray()
                    Triple(deviceRows, dueRows, partsRows)
                }
                devices = result.first
                maintenanceDueList = result.second
                inventoryParts = result.third
                if ((0 until inventoryParts.length()).none {
                    inventoryParts.optJSONObject(it)?.optInt("id") == selectedPartId
                }) selectedPartId = inventoryParts.optJSONObject(0)?.optInt("id") ?: -1
                if (selectedDevice.isBlank() && devices.length() > 0)
                    selectedDevice = devices.optJSONObject(0)?.optString("id").orEmpty()
                if (selectedDevice.isNotBlank()) {
                    loadRepairs(selectedDevice)
                    loadMaintenance(selectedDevice)
                }
                message = "فهرست دستگاه‌ها به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "دریافت دستگاه‌ها ناموفق بود." }
            finally { busy = false }
        }
    }
    LaunchedEffect(branchText, token) { refresh() }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("مدیریت دستگاه‌ها و تعمیرات", fontWeight = FontWeight.Bold)
            if (role in setOf("owner", "branch_manager")) {
                OutlinedTextField(deviceName, { deviceName = it }, label = { Text("نام دستگاه") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(deviceModel, { deviceModel = it }, label = { Text("مدل دستگاه") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(serial, { serial = it }, label = { Text("شماره سریال") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedButton(enabled = !busy && deviceName.trim().length >= 2 && branch != null, onClick = {
                    scope.launch {
                        busy = true
                        try {
                            withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/devices", "POST", token,
                                    JSONObject().put("branch_id", branch).put("name", deviceName.trim())
                                        .put("model", deviceModel.trim()).put("serial_number", serial.trim()))
                            }
                            deviceName = ""; deviceModel = ""; serial = ""; message = "دستگاه ثبت شد."; refresh()
                        } catch (e: Exception) { message = e.message ?: "ثبت دستگاه ناموفق بود." }
                        finally { busy = false }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("ثبت دستگاه جدید") }
            }
            if (maintenanceDueList.length() > 0) {
                Text("سرویس‌های نزدیک موعد", fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.error)
                for (i in 0 until maintenanceDueList.length()) {
                    val plan = maintenanceDueList.optJSONObject(i) ?: continue
                    Text(plan.optString("device_name") + " • " + plan.optString("next_due_date") +
                        (if (plan.optBoolean("overdue")) " • عقب‌افتاده" else " • نزدیک موعد"))
                }
            }
            if (devices.length() > 0) {
                Text("دستگاه موردنظر", fontWeight = FontWeight.SemiBold)
                for (i in 0 until devices.length()) {
                    val device = devices.optJSONObject(i) ?: continue
                    FilterChip(selected = selectedDevice == device.optString("id"),
                        onClick = {
                            selectedDevice = device.optString("id")
                            selectedRepair = ""
                            loadRepairs(selectedDevice)
                            loadMaintenance(selectedDevice)
                        },
                        label = { Text(device.optString("name") + " • " + device.optString("status")) })
                }
                OutlinedTextField(issue, { issue = it }, label = { Text("شرح خرابی یا سرویس") },
                    modifier = Modifier.fillMaxWidth(), maxLines = 3)
                Text("سوابق تعمیر و سرویس", fontWeight = FontWeight.Bold)
                for (i in 0 until repairs.length()) {
                    val repair = repairs.optJSONObject(i) ?: continue
                    TextButton(onClick = {
                        selectedRepair = repair.optString("id")
                        repairStatus = repair.optString("status")
                        repairCost = repair.optString("cost_toman", "0")
                        technicianNotes = repair.optString("technician_notes")
                    }) {
                        Text("درخواست " + repair.optInt("id") + " • " + repair.optString("status") +
                            " • " + repair.optString("description") + " • قطعات: " +
                            repair.optLong("parts_cost_toman") + " تومان")
                    }
                }
                Divider()
                Text("سرویس دوره‌ای و نگهداری پیشگیرانه", fontWeight = FontWeight.Bold)
                OutlinedTextField(maintenanceInterval, { maintenanceInterval = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("فاصله سرویس (روز)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(maintenanceDueDate, { maintenanceDueDate = it.normalizedDigits() },
                    label = { Text("موعد سرویس بعدی (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(maintenanceInstructions, { maintenanceInstructions = it },
                    label = { Text("دستورالعمل نگهداری") }, modifier = Modifier.fillMaxWidth(), maxLines = 2)
                Button(enabled = !busy && (maintenanceInterval.toIntOrNull() ?: 0) in 1..3650 &&
                    runCatching { LocalDate.parse(maintenanceDueDate); true }.getOrDefault(false),
                    onClick = {
                        val interval = maintenanceInterval.toIntOrNull() ?: return@Button
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/devices/" + selectedDevice + "/maintenance-plan",
                                        "PUT", token, JSONObject().put("interval_days", interval)
                                            .put("next_due_date", maintenanceDueDate)
                                            .put("instructions", maintenanceInstructions.trim()))
                                }
                                message = "برنامه سرویس دوره‌ای ذخیره شد."
                                refresh()
                            } catch (e: Exception) { message = e.message ?: "ذخیره برنامه سرویس ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره برنامه سرویس") }
                if (maintenancePlan.length() > 0) {
                    Text("موعد بعدی: " + maintenancePlan.optString("next_due_date") +
                        " • هر " + maintenancePlan.optInt("interval_days") + " روز")
                    OutlinedTextField(maintenanceNotes, { maintenanceNotes = it },
                        label = { Text("گزارش سرویس انجام‌شده") }, modifier = Modifier.fillMaxWidth(), maxLines = 2)
                    OutlinedButton(enabled = !busy, onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/devices/" + selectedDevice + "/maintenance/complete",
                                        "POST", token, JSONObject().put("notes", maintenanceNotes.trim()))
                                }
                                maintenanceNotes = ""
                                message = "سرویس دوره‌ای ثبت شد و موعد بعدی محاسبه شد."
                                refresh()
                            } catch (e: Exception) { message = e.message ?: "ثبت سرویس ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت انجام سرویس دوره‌ای") }
                }
                if (maintenanceRecords.length() > 0) {
                    Text("سوابق سرویس دوره‌ای", fontWeight = FontWeight.SemiBold)
                    for (i in 0 until maintenanceRecords.length()) {
                        val record = maintenanceRecords.optJSONObject(i) ?: continue
                        Text(record.optString("completed_at") + " • موعد بعدی: " + record.optString("next_due_date"))
                    }
                }
                val selectedRepairRow = (0 until repairs.length()).mapNotNull { repairs.optJSONObject(it) }
                    .firstOrNull { it.optString("id") == selectedRepair }
                if (selectedRepairRow != null) {
                    Text("هزینه خدمات: ${selectedRepairRow.optLong("cost_toman")} تومان • قطعات: " +
                        "${selectedRepairRow.optLong("parts_cost_toman")} تومان • جمع: " +
                        "${selectedRepairRow.optLong("total_cost_toman")} تومان",
                        fontWeight = FontWeight.SemiBold)
                    val usedParts = selectedRepairRow.optJSONArray("parts") ?: org.json.JSONArray()
                    for (i in 0 until usedParts.length()) {
                        val part = usedParts.optJSONObject(i) ?: continue
                        Text(part.optString("item_name") + " • مصرف " + part.optInt("quantity") +
                            " " + part.optString("unit", "عدد") + " • برگشتی " +
                            part.optInt("returned_quantity") + " • مانده نزد تعمیرکار " +
                            part.optInt("remaining_quantity") + " • خالص هزینه " + part.optLong("net_cost_toman") + " تومان")
                        if (part.optInt("remaining_quantity") > 0) {
                            OutlinedTextField(partReturnQuantity,
                                { partReturnQuantity = it.normalizedDigits().filter(Char::isDigit) },
                                label = { Text("تعداد برگشت همین قطعه") },
                                modifier = Modifier.fillMaxWidth(), singleLine = true)
                            OutlinedButton(enabled = !busy && (partReturnQuantity.toIntOrNull() ?: 0) in 1..part.optInt("remaining_quantity"),
                                onClick = {
                                    scope.launch {
                                        busy = true
                                        try {
                                            withContext(Dispatchers.IO) {
                                                apiRequest(apiUrl, "/v1/repairs/$selectedRepair/parts/${part.optInt("id")}/return",
                                                    "POST", token, JSONObject().put("quantity", partReturnQuantity.toInt()))
                                            }
                                            partReturnQuantity = "1"
                                            message = "برگشت قطعه ثبت شد؛ موجودی انبار و سند حسابداری اصلاح شد."
                                            loadRepairs(selectedDevice)
                                            refresh()
                                        } catch (e: Exception) { message = e.message ?: "برگشت قطعه ناموفق بود." }
                                        finally { busy = false }
                                    }
                                }, modifier = Modifier.fillMaxWidth()) { Text("ثبت برگشت قطعه به انبار") }
                        }
                    }
                }
                if (selectedRepairRow != null &&
                    selectedRepairRow.optString("status") in setOf("open", "in_progress")) {
                    Divider()
                    Text("ثبت مصرف قطعات یدکی", fontWeight = FontWeight.SemiBold)
                    if (inventoryParts.length() == 0) Text("برای این شعبه قطعه‌ای در انبار ثبت نشده است.")
                    for (i in 0 until inventoryParts.length()) {
                        val part = inventoryParts.optJSONObject(i) ?: continue
                        OutlinedButton(enabled = !busy && part.optInt("quantity") > 0 && part.optLong("average_unit_cost_toman") > 0,
                            onClick = { selectedPartId = part.optInt("id") },
                            modifier = Modifier.fillMaxWidth()) {
                            Text((if (selectedPartId == part.optInt("id")) "✓ " else "") +
                                part.optString("name") + " • موجودی " + part.optInt("quantity") +
                                " • میانگین " + part.optLong("average_unit_cost_toman") + " تومان")
                        }
                    }
                    OutlinedTextField(partQuantity, { partQuantity = it.normalizedDigits().filter(Char::isDigit) },
                        label = { Text("تعداد مصرف قطعه") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    OutlinedButton(enabled = !busy && selectedPartId > 0 && (partQuantity.toIntOrNull() ?: 0) > 0,
                        onClick = {
                            scope.launch {
                                busy = true
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/repairs/$selectedRepair/parts", "POST", token,
                                            JSONObject().put("inventory_item_id", selectedPartId)
                                                .put("quantity", partQuantity.toInt()))
                                    }
                                    message = "مصرف قطعه ثبت شد؛ موجودی انبار و سند هزینه تعمیر به‌روزرسانی شد."
                                    partQuantity = "1"
                                    loadRepairs(selectedDevice)
                                    refresh()
                                } catch (e: Exception) { message = e.message ?: "ثبت مصرف قطعه ناموفق بود." }
                                finally { busy = false }
                            }
                        }, modifier = Modifier.fillMaxWidth()) { Text("ثبت مصرف قطعه از انبار") }
                }
                if (selectedRepair.toIntOrNull() != null) {
                    Text("به‌روزرسانی درخواست انتخاب‌شده", fontWeight = FontWeight.SemiBold)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(selected = repairStatus == "in_progress", onClick = { repairStatus = "in_progress" }, label = { Text("در حال انجام") })
                        FilterChip(selected = repairStatus == "completed", onClick = { repairStatus = "completed" }, label = { Text("تکمیل شد") })
                        FilterChip(selected = repairStatus == "cancelled", onClick = { repairStatus = "cancelled" }, label = { Text("لغو") })
                    }
                    OutlinedTextField(repairCost, { repairCost = it.normalizedDigits().filter(Char::isDigit) },
                        label = { Text("هزینه خدمات و دستمزد (بدون قطعات، تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    Text("روش پرداخت هزینه تعمیر")
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(selected = repairPaymentMethod == "cash", onClick = { repairPaymentMethod = "cash" }, label = { Text("نقدی") })
                        FilterChip(selected = repairPaymentMethod == "card", onClick = { repairPaymentMethod = "card" }, label = { Text("کارت‌خوان") })
                        FilterChip(selected = repairPaymentMethod == "credit", onClick = { repairPaymentMethod = "credit" }, label = { Text("نسیه") })
                    }
                    OutlinedTextField(technicianNotes, { technicianNotes = it },
                        label = { Text("گزارش فنی و قطعه تعویض‌شده") }, modifier = Modifier.fillMaxWidth(), maxLines = 3)
                    Button(enabled = !busy && (repairCost.toLongOrNull() ?: -1) >= 0, onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/repairs/" + selectedRepair, "PATCH", token,
                                        JSONObject().put("status", repairStatus)
                                             .put("cost_toman", repairCost.toLong())
                                            .put("payment_method", repairPaymentMethod)
                                            .put("technician_notes", technicianNotes.trim()))
                                }
                                message = "وضعیت تعمیر و گزارش فنی ثبت شد."
                                loadRepairs(selectedDevice); refresh()
                            } catch (e: Exception) { message = e.message ?: "به‌روزرسانی تعمیر ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت نتیجه تعمیر") }
                }
                Button(enabled = !busy && issue.trim().length >= 3 && selectedDevice.toIntOrNull() != null,
                    onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/devices/" + selectedDevice + "/repairs", "POST", token,
                                        JSONObject().put("description", issue.trim()))
                                }
                                issue = ""; message = "درخواست تعمیر ثبت شد و دستگاه در وضعیت تعمیر قرار گرفت."; refresh()
                            } catch (e: Exception) { message = e.message ?: "ثبت خرابی ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت خرابی / درخواست تعمیر") }
            }
            OutlinedButton(onClick = { refresh() }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text("به‌روزرسانی دستگاه‌ها")
            }
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}


@Composable
private fun AttendancePanel(apiUrl: String, token: String, branchText: String, role: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()
    var eventType by remember { mutableStateOf("check_in") }
    var pendingEvent by remember { mutableStateOf("") }
    var latitude by remember { mutableStateOf("") }
    var longitude by remember { mutableStateOf("") }
    var radius by remember { mutableStateOf("150") }
    var history by remember { mutableStateOf(org.json.JSONArray()) }
    var shiftList by remember { mutableStateOf(org.json.JSONArray()) }
    var staffList by remember { mutableStateOf(org.json.JSONArray()) }
    var leaveList by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedStaffId by remember { mutableStateOf("") }
    var shiftDate by remember { mutableStateOf(LocalDate.now().toString()) }
    var shiftStart by remember { mutableStateOf("08:00") }
    var shiftEnd by remember { mutableStateOf("16:00") }
    var leaveStart by remember { mutableStateOf(LocalDate.now().toString()) }
    var leaveEnd by remember { mutableStateOf(LocalDate.now().toString()) }
    var leaveReason by remember { mutableStateOf("") }
    var timesheetStart by remember { mutableStateOf(LocalDate.now().withDayOfMonth(1).toString()) }
    var timesheetEnd by remember { mutableStateOf(LocalDate.now().toString()) }
    var timesheet by remember { mutableStateOf(JSONObject()) }
    var message by remember { mutableStateOf("ثبت حضور و خروج با موقعیت مکانی شعبه انجام می‌شود.") }
    var busy by remember { mutableStateOf(false) }

    fun currentLocation(): android.location.Location? {
        val manager = context.getSystemService(Context.LOCATION_SERVICE) as android.location.LocationManager
        val candidates = listOf(
            runCatching { manager.getLastKnownLocation(android.location.LocationManager.GPS_PROVIDER) }.getOrNull(),
            runCatching { manager.getLastKnownLocation(android.location.LocationManager.NETWORK_PROVIDER) }.getOrNull(),
            runCatching { manager.getLastKnownLocation(android.location.LocationManager.PASSIVE_PROVIDER) }.getOrNull()
        ).filterNotNull().filter {
            System.currentTimeMillis() - it.time <= 120_000L && it.accuracy <= 100f
        }
        return candidates.maxByOrNull { it.time }
    }
    fun refreshHistory() {
        if (branch == null || branch !in 1..9) return
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    val endpoint = if (role in setOf("owner", "branch_manager"))
                        "/v1/attendance/summary?branch_id=" + branch
                    else "/v1/attendance/me?branch_id=" + branch
                    val events = apiRequest(apiUrl, endpoint, accessToken = token)
                        .optJSONArray("events") ?: org.json.JSONArray()
                    val shifts = apiRequest(apiUrl, "/v1/attendance/shifts?branch_id=" + branch,
                        accessToken = token).optJSONArray("shifts") ?: org.json.JSONArray()
                    events to shifts
                }
                history = result.first
                shiftList = result.second
            } catch (e: Exception) { message = e.message ?: "دریافت سابقه حضور ناموفق بود." }
        }
    }
    fun submitEvent(kind: String) {
        if (branch == null || branch !in 1..9) { message = "شماره شعبه معتبر نیست."; return }
        val location = currentLocation()
        if (location == null) {
            message = "موقعیت تازه GPS پیدا نشد؛ مکان‌یابی گوشی را روشن کنید و دوباره تلاش کنید."
            return
        }
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/attendance/events", "POST", token,
                        JSONObject().put("branch_id", branch).put("event_type", kind)
                            .put("latitude", location.latitude).put("longitude", location.longitude)
                            .put("accuracy_m", location.accuracy.toDouble()))
                }
                message = if (kind == "check_in") "ورود با موفقیت ثبت شد." else "خروج با موفقیت ثبت شد."
                refreshHistory()
            } catch (e: Exception) { message = e.message ?: "ثبت حضور ناموفق بود." }
            finally { busy = false }
        }
    }
    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted && pendingEvent.isNotBlank()) submitEvent(pendingEvent)
        else message = "برای ثبت حضور، مجوز موقعیت مکانی لازم است."
        pendingEvent = ""
    }
    fun requestOrSubmit(kind: String) {
        if (context.checkSelfPermission(android.Manifest.permission.ACCESS_FINE_LOCATION) !=
            android.content.pm.PackageManager.PERMISSION_GRANTED) {
            pendingEvent = kind
            permissionLauncher.launch(android.Manifest.permission.ACCESS_FINE_LOCATION)
        } else submitEvent(kind)
    }
    fun refreshWorkforce() {
        if (branch == null) return
        scope.launch {
            try {
                val pair = withContext(Dispatchers.IO) {
                    if (role in setOf("owner", "branch_manager")) {
                        val staff = apiRequest(apiUrl, "/v1/attendance/staff?branch_id=" + branch, accessToken = token)
                            .optJSONArray("staff") ?: org.json.JSONArray()
                        val leaves = apiRequest(apiUrl, "/v1/attendance/leaves?branch_id=" + branch + "&status=pending",
                            accessToken = token).optJSONArray("leaves") ?: org.json.JSONArray()
                        staff to leaves
                    } else {
                        val leaves = apiRequest(apiUrl, "/v1/attendance/leaves?branch_id=" + branch,
                            accessToken = token).optJSONArray("leaves") ?: org.json.JSONArray()
                        org.json.JSONArray() to leaves
                    }
                }
                staffList = pair.first
                leaveList = pair.second
                if (selectedStaffId.isBlank() && staffList.length() > 0)
                    selectedStaffId = staffList.optJSONObject(0)?.optString("id").orEmpty()
            } catch (e: Exception) { message = e.message ?: "دریافت برنامه کارکنان ناموفق بود." }
        }
    }
    fun loadTimesheet() {
        if (branch == null || role !in setOf("owner", "branch_manager", "accountant")) return
        val valid = runCatching {
            !LocalDate.parse(timesheetEnd).isBefore(LocalDate.parse(timesheetStart)) &&
                java.time.temporal.ChronoUnit.DAYS.between(LocalDate.parse(timesheetStart), LocalDate.parse(timesheetEnd)) <= 30
        }.getOrDefault(false)
        if (!valid) { message = "بازه گزارش کارکرد باید معتبر و حداکثر ۳۱ روز باشد."; return }
        scope.launch {
            busy = true
            try {
                timesheet = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/attendance/timesheet?branch_id=" + branch +
                        "&start_date=" + timesheetStart + "&end_date=" + timesheetEnd,
                        accessToken = token)
                }
                message = "گزارش کارکرد دریافت شد."
            } catch (e: Exception) { message = e.message ?: "دریافت گزارش کارکرد ناموفق بود." }
            finally { busy = false }
        }
    }
    fun submitLeave() {
        if (branch == null || leaveReason.trim().length < 3 || leaveStart.isBlank() || leaveEnd.isBlank()) {
            message = "تاریخ‌ها و علت مرخصی را کامل وارد کنید."; return
        }
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/attendance/leaves", "POST", token,
                        JSONObject().put("branch_id", branch).put("start_date", leaveStart)
                            .put("end_date", leaveEnd).put("reason", leaveReason.trim()))
                }
                leaveReason = ""
                message = "درخواست مرخصی ثبت شد."
                refreshWorkforce()
            } catch (e: Exception) { message = e.message ?: "ثبت مرخصی ناموفق بود." }
            finally { busy = false }
        }
    }
    fun reviewLeave(id: Int, status: String) {
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/attendance/leaves/" + id, "PATCH", token,
                        JSONObject().put("status", status))
                }
                message = if (status == "approved") "مرخصی تأیید شد." else "درخواست مرخصی رد شد."
                refreshWorkforce()
            } catch (e: Exception) { message = e.message ?: "بررسی مرخصی ناموفق بود." }
            finally { busy = false }
        }
    }
    fun createShift() {
        if (branch == null || selectedStaffId.isBlank()) { message = "ابتدا کارمند را انتخاب کنید."; return }
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/attendance/shifts", "POST", token,
                        JSONObject().put("user_id", selectedStaffId).put("branch_id", branch)
                            .put("shift_date", shiftDate).put("starts_at", shiftStart)
                            .put("ends_at", shiftEnd))
                }
                message = "شیفت کارمند ثبت شد."
            } catch (e: Exception) { message = e.message ?: "ثبت شیفت ناموفق بود." }
            finally { busy = false }
        }
    }
    LaunchedEffect(branchText, token) { refreshHistory(); refreshWorkforce() }

    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("حضور و غیاب هوشمند شعبه", fontWeight = FontWeight.Bold)
            Text("شعبه " + branchText + " • موقعیت با زمان سرور و محدوده مجاز کنترل می‌شود.",
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (role == "owner") {
                Text("تنظیم محدوده جغرافیایی شعبه", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(latitude, { latitude = it }, label = { Text("عرض جغرافیایی") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(longitude, { longitude = it }, label = { Text("طول جغرافیایی") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(radius, { radius = it.normalizedDigits().filter(Char::isDigit) },
                    label = { Text("شعاع مجاز (متر)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedButton(onClick = {
                    if (context.checkSelfPermission(android.Manifest.permission.ACCESS_FINE_LOCATION) !=
                        android.content.pm.PackageManager.PERMISSION_GRANTED) {
                        permissionLauncher.launch(android.Manifest.permission.ACCESS_FINE_LOCATION)
                        message = "مجوز موقعیت را بدهید و دوباره برای دریافت مختصات بزنید."
                    } else {
                        val loc = currentLocation()
                        if (loc == null) message = "موقعیت تازه پیدا نشد؛ GPS را روشن کنید."
                        else {
                            latitude = loc.latitude.toString()
                            longitude = loc.longitude.toString()
                            message = "مختصات فعلی دریافت شد؛ پس از بررسی، محدوده را ذخیره کنید."
                        }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("دریافت مختصات فعلی شعبه با GPS") }
                Button(enabled = !busy && branch != null && (latitude.toDoubleOrNull() ?: 999.0) in -90.0..90.0 &&
                    (longitude.toDoubleOrNull() ?: 999.0) in -180.0..180.0 && (radius.toIntOrNull() ?: 0) in 30..1000,
                    onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/attendance/geofence", "PUT", token,
                                        JSONObject().put("branch_id", branch).put("latitude", latitude.toDouble())
                                            .put("longitude", longitude.toDouble()).put("radius_m", radius.toInt())
                                            .put("enabled", true))
                                }
                                message = "محدوده حضور شعبه ذخیره شد."
                            } catch (e: Exception) { message = e.message ?: "ذخیره محدوده ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره محدوده مجاز حضور") }
                Divider()
            }
            if (role in setOf("staff", "technician", "branch_manager")) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(enabled = !busy, onClick = { requestOrSubmit("check_in") },
                        modifier = Modifier.weight(1f)) { Text("ثبت ورود") }
                    OutlinedButton(enabled = !busy, onClick = { requestOrSubmit("check_out") },
                        modifier = Modifier.weight(1f)) { Text("ثبت خروج") }
                }
            }
            OutlinedButton(enabled = !busy, onClick = { refreshHistory() },
                modifier = Modifier.fillMaxWidth()) { Text("دریافت سابقه حضور") }
            if (role in setOf("staff", "technician", "branch_manager")) {
                Divider()
                Text("درخواست مرخصی", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(leaveStart, { leaveStart = it.normalizedDigits() },
                    label = { Text("تاریخ شروع (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(leaveEnd, { leaveEnd = it.normalizedDigits() },
                    label = { Text("تاریخ پایان (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(leaveReason, { leaveReason = it },
                    label = { Text("علت درخواست") }, modifier = Modifier.fillMaxWidth(), minLines = 2)
                Button(enabled = !busy, onClick = { submitLeave() }, modifier = Modifier.fillMaxWidth()) {
                    Text("ارسال درخواست مرخصی")
                }
                if (role !in setOf("owner", "branch_manager") && leaveList.length() > 0) {
                    Text("وضعیت درخواست‌های من", fontWeight = FontWeight.SemiBold)
                    for (i in 0 until leaveList.length()) {
                        val leave = leaveList.optJSONObject(i) ?: continue
                        Text(leave.optString("start_date") + " تا " + leave.optString("end_date") +
                            " • " + when (leave.optString("status")) {
                                "approved" -> "تأیید شده"
                                "rejected" -> "رد شده"
                                else -> "در انتظار بررسی"
                            })
                    }
                }
            }
            if (role in setOf("owner", "branch_manager")) {
                Divider()
                Text("برنامه‌ریزی شیفت کارکنان", fontWeight = FontWeight.SemiBold)
                if (staffList.length() == 0) Text("برای این شعبه کارمند فعالی ثبت نشده است.")
                for (i in 0 until staffList.length()) {
                    val employee = staffList.optJSONObject(i) ?: continue
                    val id = employee.optString("id")
                    OutlinedButton(enabled = !busy, onClick = { selectedStaffId = id },
                        modifier = Modifier.fillMaxWidth()) {
                        Text((if (selectedStaffId == id) "✓ " else "") + employee.optString("username") +
                            " • " + employee.optString("role"))
                    }
                }
                OutlinedTextField(shiftDate, { shiftDate = it.normalizedDigits() },
                    label = { Text("تاریخ شیفت (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(shiftStart, { shiftStart = it.normalizedDigits() },
                        label = { Text("شروع (HH:MM)") }, modifier = Modifier.weight(1f), singleLine = true)
                    OutlinedTextField(shiftEnd, { shiftEnd = it.normalizedDigits() },
                        label = { Text("پایان (HH:MM)") }, modifier = Modifier.weight(1f), singleLine = true)
                }
                Button(enabled = !busy && selectedStaffId.isNotBlank(), onClick = { createShift() },
                    modifier = Modifier.fillMaxWidth()) { Text("ثبت شیفت انتخاب‌شده") }
                Divider()
                Text("درخواست‌های مرخصی در انتظار", fontWeight = FontWeight.SemiBold)
                for (i in 0 until leaveList.length()) {
                    val leave = leaveList.optJSONObject(i) ?: continue
                    Text("کارمند: " + leave.optString("username", leave.optString("user_id")) + " • " +
                        leave.optString("start_date") + " تا " + leave.optString("end_date") +
                        "\nعلت: " + leave.optString("reason"))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(enabled = !busy, onClick = { reviewLeave(leave.optInt("id"), "approved") },
                            modifier = Modifier.weight(1f)) { Text("تأیید") }
                        OutlinedButton(enabled = !busy, onClick = { reviewLeave(leave.optInt("id"), "rejected") },
                            modifier = Modifier.weight(1f)) { Text("رد") }
                    }
                }
                OutlinedButton(enabled = !busy, onClick = { refreshWorkforce() },
                    modifier = Modifier.fillMaxWidth()) { Text("به‌روزرسانی شیفت و مرخصی") }
                Divider()
                Text("گزارش کارکرد، تأخیر و اضافه‌کاری", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(timesheetStart, { timesheetStart = it.normalizedDigits() },
                    label = { Text("از تاریخ (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(timesheetEnd, { timesheetEnd = it.normalizedDigits() },
                    label = { Text("تا تاریخ (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Button(enabled = !busy, onClick = { loadTimesheet() }, modifier = Modifier.fillMaxWidth()) {
                    Text("محاسبه کارکرد شعبه")
                }
                if (timesheet.length() > 0) {
                    val totals = timesheet.optJSONObject("totals") ?: JSONObject()
                    Text("کارکرد: ${totals.optInt("worked_minutes")} دقیقه • تأخیر: ${totals.optInt("late_minutes")} دقیقه • اضافه‌کاری: ${totals.optInt("overtime_minutes")} دقیقه")
                    val rows = timesheet.optJSONArray("rows") ?: org.json.JSONArray()
                    for (i in 0 until rows.length()) {
                        val row = rows.optJSONObject(i) ?: continue
                        Text(row.optString("username") + " • " + row.optString("date") +
                            " • کارکرد " + row.optInt("worked_minutes") + " دقیقه" +
                            " • تأخیر " + row.optInt("late_minutes") +
                            " • اضافه‌کاری " + row.optInt("overtime_minutes") +
                            " • " + when (row.optString("status")) {
                                "approved_leave" -> "مرخصی تأییدشده"
                                "absent" -> "غایب"
                                "incomplete" -> "ورود/خروج ناقص"
                                else -> "حاضر"
                            })
                        Divider()
                    }
                }
            }
            if (shiftList.length() > 0) {
                Divider()
                Text("برنامه شیفت", fontWeight = FontWeight.SemiBold)
                for (i in 0 until shiftList.length()) {
                    val shift = shiftList.optJSONObject(i) ?: continue
                    Text(shift.optString("username", "کارمند") + " • " + shift.optString("shift_date") + " • " + shift.optString("starts_at") +
                        " تا " + shift.optString("ends_at") + " • " + shift.optString("note"))
                }
            }
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
            for (i in 0 until history.length()) {
                val item = history.optJSONObject(i) ?: continue
                Text((if (item.optString("event_type") == "check_in") "ورود" else "خروج") +
                    " • " + item.optString("username", "سوابق من") +
                    " • " + item.optString("branch_name", "شعبه " + item.optInt("branch_id")) +
                    " • " + item.optString("server_time") + " • فاصله: " +
                    item.optDouble("distance_m").toInt() + " متر")
            }
        }
    }
}

@Composable
private fun PayrollPanel(apiUrl: String, token: String, branchText: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()
    var staff by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedUser by remember { mutableStateOf("") }
    var selectedName by remember { mutableStateOf("") }
    var baseSalary by remember { mutableStateOf("") }
    var allowance by remember { mutableStateOf("0") }
    var overtimeRate by remember { mutableStateOf("0") }
    var lateRate by remember { mutableStateOf("0") }
    var manualDeduction by remember { mutableStateOf("0") }
    var period by remember { mutableStateOf(LocalDate.now().toString().take(7)) }
    var note by remember { mutableStateOf("") }
    var payrollRows by remember { mutableStateOf(org.json.JSONArray()) }
    var compensationRows by remember { mutableStateOf(org.json.JSONArray()) }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("حقوق کارکنان فقط برای مالک و حسابدار قابل مشاهده است.") }
    var pendingPayslipBytes by remember { mutableStateOf<ByteArray?>(null) }
    val savePayslip = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/pdf")
    ) { uri ->
        if (uri != null) {
            try {
                pendingPayslipBytes?.let { bytes ->
                    context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    message = "فیش حقوقی به صورت PDF ذخیره شد."
                }
            } catch (e: Exception) { message = e.message ?: "ذخیره فیش حقوقی ناموفق بود." }
        } else message = "ذخیره فیش حقوقی لغو شد."
    }

    fun refresh() {
        if (branch == null) return
        scope.launch {
            busy = true
            try {
                val data = withContext(Dispatchers.IO) {
                    val employees = apiRequest(apiUrl, "/v1/attendance/staff?branch_id=$branch", accessToken = token)
                    val records = apiRequest(apiUrl, "/v1/payroll?branch_id=$branch", accessToken = token)
                    val compensation = apiRequest(apiUrl, "/v1/payroll/compensation?branch_id=$branch", accessToken = token)
                    Triple(employees, records, compensation)
                }
                staff = data.first.optJSONArray("staff") ?: org.json.JSONArray()
                payrollRows = data.second.optJSONArray("payroll") ?: org.json.JSONArray()
                val profiles = data.third.optJSONArray("compensation") ?: org.json.JSONArray()
                compensationRows = profiles
                if (selectedUser.isBlank() && staff.length() > 0) {
                    val first = staff.optJSONObject(0) ?: JSONObject()
                    selectedUser = first.optString("id")
                    selectedName = first.optString("username")
                }
                for (i in 0 until profiles.length()) {
                    val profile = profiles.optJSONObject(i) ?: continue
                    if (profile.optString("user_id") == selectedUser) {
                        baseSalary = profile.optLong("monthly_base_toman").toString()
                        allowance = profile.optLong("fixed_allowance_toman").toString()
                        overtimeRate = profile.optLong("overtime_hourly_toman").toString()
                        lateRate = profile.optLong("late_hourly_deduction_toman").toString()
                        break
                    }
                }
                message = "اطلاعات کارکنان و فیش‌های حقوقی به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "دریافت اطلاعات حقوق ناموفق بود." }
            finally { busy = false }
        }
    }

    fun saveCompensation() {
        val b = branch
        val base = baseSalary.normalizedDigits().replace(",", "").toLongOrNull()
        val fixed = allowance.normalizedDigits().replace(",", "").toLongOrNull()
        val over = overtimeRate.normalizedDigits().replace(",", "").toLongOrNull()
        val late = lateRate.normalizedDigits().replace(",", "").toLongOrNull()
        if (b == null || selectedUser.isBlank() || base == null || fixed == null || over == null || late == null ||
            listOf(base, fixed, over, late).any { it < 0 }) {
            message = "مبالغ حقوق و نرخ‌ها باید عدد صحیح و غیرمنفی باشند."
            return
        }
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/payroll/compensation", "PUT", token,
                        JSONObject().put("user_id", selectedUser).put("branch_id", b)
                            .put("monthly_base_toman", base).put("fixed_allowance_toman", fixed)
                            .put("overtime_hourly_toman", over).put("late_hourly_deduction_toman", late))
                }
                message = "قرارداد مالی کارمند ذخیره شد."
                refresh()
            } catch (e: Exception) { message = e.message ?: "ذخیره حقوق پایه ناموفق بود." }
            finally { busy = false }
        }
    }

    fun generate() {
        val b = branch
        val deduction = manualDeduction.normalizedDigits().replace(",", "").toLongOrNull()
        if (b == null || selectedUser.isBlank() || !Regex("\\d{4}-(0[1-9]|1[0-2])").matches(period) ||
            deduction == null || deduction < 0) {
            message = "کارمند، ماه حقوق و کسورات را درست وارد کنید."
            return
        }
        scope.launch {
            busy = true
            try {
                withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/payroll/generate", "POST", token,
                        JSONObject().put("user_id", selectedUser).put("branch_id", b)
                            .put("period", period).put("manual_deduction_toman", deduction)
                            .put("note", note.trim()))
                }
                message = "فیش حقوقی ساخته شد؛ برای جلوگیری از پرداخت تکراری، فیش موجود دوباره ساخته نمی‌شود."
                refresh()
            } catch (e: Exception) { message = e.message ?: "ساخت فیش حقوقی ناموفق بود." }
            finally { busy = false }
        }
    }

    LaunchedEffect(selectedUser, compensationRows) {
        if (selectedUser.isNotBlank()) {
            for (i in 0 until compensationRows.length()) {
                val profile = compensationRows.optJSONObject(i) ?: continue
                if (profile.optString("user_id") == selectedUser) {
                    baseSalary = profile.optLong("monthly_base_toman").toString()
                    allowance = profile.optLong("fixed_allowance_toman").toString()
                    overtimeRate = profile.optLong("overtime_hourly_toman").toString()
                    lateRate = profile.optLong("late_hourly_deduction_toman").toString()
                    break
                }
            }
        }
    }
    LaunchedEffect(branchText, token) { refresh() }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Text("حقوق و دستمزد کارکنان", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text("محاسبه حقوق پایه، مزایا، اضافه‌کاری و کسر تأخیر بر اساس حضور ثبت‌شده",
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            if (staff.length() == 0) Text("کارمند فعالی برای این شعبه یافت نشد.")
            for (i in 0 until staff.length()) {
                val employee = staff.optJSONObject(i) ?: continue
                val id = employee.optString("id")
                OutlinedButton(enabled = !busy, onClick = {
                    selectedUser = id
                    selectedName = employee.optString("username")
                    baseSalary = ""; allowance = "0"; overtimeRate = "0"; lateRate = "0"
                }, modifier = Modifier.fillMaxWidth()) {
                    Text((if (selectedUser == id) "✓ " else "") + employee.optString("username") +
                        " • " + employee.optString("role"))
                }
            }
            if (selectedUser.isNotBlank()) {
                Text("تنظیم قرارداد: $selectedName", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(baseSalary, { baseSalary = it.normalizedDigits() },
                    label = { Text("حقوق پایه ماهانه (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(allowance, { allowance = it.normalizedDigits() },
                    label = { Text("مزایای ثابت ماهانه (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(overtimeRate, { overtimeRate = it.normalizedDigits() },
                    label = { Text("نرخ هر ساعت اضافه‌کاری (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(lateRate, { lateRate = it.normalizedDigits() },
                    label = { Text("کسر هر ساعت تأخیر (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Button(enabled = !busy, onClick = { saveCompensation() }, modifier = Modifier.fillMaxWidth()) {
                    Text("ذخیره حقوق و نرخ‌های کارمند")
                }
                Divider()
                Text("صدور فیش حقوقی", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(period, { period = it.normalizedDigits() },
                    label = { Text("ماه حقوق (YYYY-MM)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(manualDeduction, { manualDeduction = it.normalizedDigits() },
                    label = { Text("سایر کسورات (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(note, { note = it }, label = { Text("توضیحات فیش") },
                    modifier = Modifier.fillMaxWidth(), minLines = 2)
                Button(enabled = !busy, onClick = { generate() }, modifier = Modifier.fillMaxWidth()) {
                    Text("محاسبه و صدور فیش حقوقی")
                }
            }
            Divider()
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("فیش‌های ثبت‌شده", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                TextButton(enabled = !busy, onClick = { refresh() }) { Text("به‌روزرسانی") }
            }
            for (i in 0 until payrollRows.length()) {
                val row = payrollRows.optJSONObject(i) ?: continue
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                    Column(Modifier.fillMaxWidth().padding(11.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(row.optString("username") + " • " + row.optString("period"), fontWeight = FontWeight.Bold)
                        Text("خالص پرداختی: " + row.optLong("net_payable_toman") + " تومان")
                        Text("اضافه‌کاری: " + row.optInt("overtime_minutes") + " دقیقه • تأخیر: " +
                            row.optInt("late_minutes") + " دقیقه")
                        Text(if (row.optString("status") == "paid") "پرداخت‌شده" else "در انتظار پرداخت")
                        OutlinedButton(enabled = !busy, onClick = {
                            try {
                                pendingPayslipBytes = createPayrollPdf(row)
                                savePayslip.launch("Mahdyar-Payslip-${row.optString("period")}-${row.optInt("id")}.pdf")
                            } catch (e: Exception) { message = e.message ?: "ساخت PDF فیش ناموفق بود." }
                        }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره فیش حقوقی PDF") }
                        if (row.optString("status") != "paid") {
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedButton(enabled = !busy, onClick = {
                                    scope.launch {
                                        busy = true
                                        try {
                                            withContext(Dispatchers.IO) {
                                                apiRequest(apiUrl, "/v1/payroll/${row.optInt("id")}/paid", "POST", token,
                                                    JSONObject().put("payment_method", "cash"))
                                            }
                                            message = "پرداخت نقدی ثبت و در حسابداری شعبه به‌عنوان هزینه حقوق سند شد."
                                            refresh()
                                        } catch (e: Exception) { message = e.message ?: "ثبت پرداخت نقدی ناموفق بود." }
                                        finally { busy = false }
                                    }
                                }, modifier = Modifier.weight(1f)) { Text("پرداخت نقدی") }
                                OutlinedButton(enabled = !busy, onClick = {
                                    scope.launch {
                                        busy = true
                                        try {
                                            withContext(Dispatchers.IO) {
                                                apiRequest(apiUrl, "/v1/payroll/${row.optInt("id")}/paid", "POST", token,
                                                    JSONObject().put("payment_method", "card"))
                                            }
                                            message = "پرداخت کارتی ثبت و در حسابداری شعبه به‌عنوان هزینه حقوق سند شد."
                                            refresh()
                                        } catch (e: Exception) { message = e.message ?: "ثبت پرداخت کارتی ناموفق بود." }
                                        finally { busy = false }
                                    }
                                }, modifier = Modifier.weight(1f)) { Text("پرداخت کارت/بانک") }
                            }
                        }
                    }
                }
            }
            Text(message, color = if (message.contains("موفق") || message.contains("ذخیره") || message.contains("ساخته شد"))
                MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun MyPayrollPanel(apiUrl: String, token: String, branchText: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val branch = branchText.normalizedDigits().toIntOrNull()
    var rows by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedPdf by remember { mutableStateOf<ByteArray?>(null) }
    var message by remember { mutableStateOf("فیش‌های حقوقی شخصی شما در این بخش نمایش داده می‌شود.") }
    var busy by remember { mutableStateOf(false) }
    val savePdf = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/pdf")
    ) { uri ->
        if (uri != null) {
            try {
                selectedPdf?.let { bytes ->
                    context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    message = "فیش حقوقی ذخیره شد."
                }
            } catch (e: Exception) { message = e.message ?: "ذخیره فیش ناموفق بود." }
        } else message = "ذخیره فیش لغو شد."
    }
    fun refresh() {
        if (branch == null) return
        scope.launch {
            busy = true
            try {
                rows = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/payroll/me?branch_id=$branch", accessToken = token)
                        .optJSONArray("payroll") ?: org.json.JSONArray()
                }
                message = if (rows.length() == 0) "هنوز فیش حقوقی برای شما صادر نشده است." else "فیش‌های حقوقی شما دریافت شد."
            } catch (e: Exception) { message = e.message ?: "دریافت فیش‌های حقوقی ناموفق بود." }
            finally { busy = false }
        }
    }
    LaunchedEffect(branchText, token) { refresh() }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Text("فیش‌های حقوقی من", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text("فقط فیش‌های متعلق به حساب کاربری خودتان نمایش داده می‌شود.",
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            for (i in 0 until rows.length()) {
                val row = rows.optJSONObject(i) ?: continue
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                    Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                        Text("دوره ${row.optString("period")}", fontWeight = FontWeight.Bold)
                        Text("مبلغ خالص: ${row.optLong("net_payable_toman")} تومان")
                        Text("وضعیت: " + if (row.optString("status") == "paid") "پرداخت‌شده" else "در انتظار پرداخت")
                        Text("اضافه‌کاری: ${row.optInt("overtime_minutes")} دقیقه • تأخیر: ${row.optInt("late_minutes")} دقیقه")
                        OutlinedButton(enabled = !busy, onClick = {
                            try {
                                selectedPdf = createPayrollPdf(row)
                                savePdf.launch("Mahdyar-My-Payslip-${row.optString("period")}.pdf")
                            } catch (e: Exception) { message = e.message ?: "ساخت PDF فیش ناموفق بود." }
                        }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره فیش PDF") }
                    }
                }
            }
            OutlinedButton(enabled = !busy, onClick = { refresh() }, modifier = Modifier.fillMaxWidth()) {
                Text("به‌روزرسانی فیش‌ها")
            }
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun InventoryPanel(apiUrl: String, token: String, branches: List<BranchUi>, role: String) {
    var branch by remember { mutableStateOf(branches.firstOrNull()?.number?.toString() ?: "1") }
    var name by remember { mutableStateOf("") }
    var unit by remember { mutableStateOf("بسته") }
    var qty by remember { mutableStateOf("") }
    var unitCost by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("in") }
    var items by remember { mutableStateOf(org.json.JSONArray()) }
    var lowStockAlerts by remember { mutableStateOf(org.json.JSONArray()) }
    var selectedStockId by remember { mutableStateOf(-1) }
    var minimumQty by remember { mutableStateOf("0") }
    var countedQty by remember { mutableStateOf("") }
    var targetBranch by remember { mutableStateOf("") }
    var transferItem by remember { mutableStateOf("") }
    var transferQuantity by remember { mutableStateOf("") }
    var transfers by remember { mutableStateOf(org.json.JSONArray()) }
    var totalStockValue by remember { mutableStateOf(0L) }
    var unvaluedItems by remember { mutableStateOf(0) }
    var message by remember { mutableStateOf("برای دریافت موجودی، دکمه را بزنید.") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun refresh() {
        val id = branch.normalizedDigits().toIntOrNull()
        if (id == null || id !in 1..9 || token.isBlank()) { message = "ورود و شماره شعبه معتبر لازم است."; return }
        busy = true
        scope.launch {
            try {
                val data = withContext(Dispatchers.IO) {
                    val core = Triple(
                        apiRequest(apiUrl, "/v1/inventory?branch_id=$id", accessToken = token).optJSONArray("items") ?: org.json.JSONArray(),
                        apiRequest(apiUrl, "/v1/inventory/transfers?branch_id=$id&limit=20", accessToken = token).optJSONArray("transfers") ?: org.json.JSONArray(),
                        apiRequest(apiUrl, "/v1/inventory/alerts?branch_id=$id", accessToken = token).optJSONArray("alerts") ?: org.json.JSONArray()
                    )
                    val valuation = apiRequest(apiUrl, "/v1/inventory/valuation?branch_id=$id", accessToken = token)
                    core to valuation
                }
                items = data.first.first
                transfers = data.first.second
                lowStockAlerts = data.first.third
                totalStockValue = data.second.optLong("total_stock_value_toman")
                unvaluedItems = data.second.optInt("unvalued_items")
                if (selectedStockId < 0 && items.length() > 0) selectedStockId = items.optJSONObject(0)?.optInt("id") ?: -1
                if (transferItem.isBlank() && items.length() > 0) transferItem = items.optJSONObject(0)?.optString("name").orEmpty()
                message = "موجودی و سوابق انتقال به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "خطا در دریافت موجودی" }
            finally { busy = false }
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("موجودی شعبه", fontWeight = FontWeight.Bold)
                Text("ارزش دفتری موجودی: $totalStockValue تومان • اقلام بدون بهای ثبت‌شده: $unvaluedItems", color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.SemiBold)
                OutlinedTextField(branch, { branch = it.normalizedDigits().filter(Char::isDigit) }, label = { Text("شماره شعبه") }, singleLine = true)
                Button(onClick = { refresh() }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("دریافت موجودی") }
                Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
                for (i in 0 until items.length()) {
                    val item = items.optJSONObject(i) ?: continue
                    FilterChip(selected = selectedStockId == item.optInt("id"),
                        onClick = {
                            selectedStockId = item.optInt("id")
                            countedQty = item.optString("quantity")
                            minimumQty = item.optString("minimum_quantity", "0")
                        }, label = { Text("${item.optString("name")} : ${item.optInt("quantity")} ${item.optString("unit")} • واحد ${item.optLong("average_unit_cost_toman")} تومان") })
                }
                if (role in setOf("owner", "branch_manager", "warehouse") && selectedStockId > 0) {
                    Divider()
                    Text("انبارگردانی و حداقل موجودی", fontWeight = FontWeight.SemiBold)
                    OutlinedTextField(minimumQty, { minimumQty = it.normalizedDigits().filter(Char::isDigit) },
                        label = { Text("حداقل موجودی هشدار") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    OutlinedButton(enabled = !busy && (minimumQty.toIntOrNull() ?: -1) >= 0,
                        onClick = {
                            val id = branch.normalizedDigits().toIntOrNull() ?: return@OutlinedButton
                            scope.launch {
                                busy = true
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/inventory/items/$selectedStockId/minimum-stock", "PUT", token,
                                            JSONObject().put("minimum_quantity", minimumQty.toInt()))
                                    }
                                    message = "حداقل موجودی ثبت شد."; refresh()
                                } catch (e: Exception) { message = e.message ?: "ثبت حداقل موجودی ناموفق بود." }
                                finally { busy = false }
                            }
                        }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره حداقل موجودی") }
                    OutlinedTextField(countedQty, { countedQty = it.normalizedDigits().filter(Char::isDigit) },
                        label = { Text("تعداد واقعی شمارش‌شده") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    Button(enabled = !busy && (countedQty.toIntOrNull() ?: -1) >= 0,
                        onClick = {
                            val id = branch.normalizedDigits().toIntOrNull() ?: return@Button
                            scope.launch {
                                busy = true
                                try {
                                    val counts = org.json.JSONArray().put(JSONObject()
                                        .put("item_id", selectedStockId).put("counted_quantity", countedQty.toInt()))
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/inventory/stocktakes", "POST", token,
                                            JSONObject().put("branch_id", id).put("note", "انبارگردانی از اپ مهدیار")
                                                .put("items", counts))
                                    }
                                    message = "نتیجه انبارگردانی ثبت و موجودی اصلاح شد."; refresh()
                                } catch (e: Exception) { message = e.message ?: "انبارگردانی ناموفق بود." }
                                finally { busy = false }
                            }
                        }, modifier = Modifier.fillMaxWidth()) { Text("ثبت شمارش واقعی") }
                }
                if (lowStockAlerts.length() > 0) {
                    Text("هشدار کمبود موجودی", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Bold)
                    for (i in 0 until lowStockAlerts.length()) {
                        val alert = lowStockAlerts.optJSONObject(i) ?: continue
                        Text(alert.optString("name") + " • موجودی " + alert.optInt("quantity") +
                            " • حداقل " + alert.optInt("minimum_quantity"))
                    }
                }
            }
        }
        if (role in setOf("owner", "branch_manager", "warehouse")) {
        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("ثبت گردش کالا", fontWeight = FontWeight.Bold)
                OutlinedTextField(name, { name = it }, modifier = Modifier.fillMaxWidth(), label = { Text("نام کالا") })
                OutlinedTextField(unit, { unit = it }, modifier = Modifier.fillMaxWidth(), label = { Text("واحد") })
                OutlinedTextField(qty, { qty = it.normalizedDigits().filter(Char::isDigit) }, modifier = Modifier.fillMaxWidth(), label = { Text("تعداد") })
                if (kind == "in") OutlinedTextField(unitCost, { unitCost = it.normalizedDigits().filter(Char::isDigit) }, modifier = Modifier.fillMaxWidth(), label = { Text("بهای هر واحد ورودی به تومان (اختیاری)") })
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = kind == "in", onClick = { kind = "in" }, label = { Text("ورود") })
                    FilterChip(selected = kind == "out", onClick = { kind = "out" }, label = { Text("خروج") })
                    FilterChip(selected = kind == "waste", onClick = { kind = "waste" }, label = { Text("ضایعات") })
                }
                Button(enabled = !busy && name.trim().length >= 2 && (qty.toIntOrNull() ?: 0) > 0,
                    onClick = {
                        val id = branch.normalizedDigits().toIntOrNull() ?: return@Button
                        busy = true
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/inventory/adjustments", "POST", token,
                                        JSONObject().put("branch_id", id).put("item_name", name.trim())
                                            .put("unit", unit.trim()).put("movement_type", kind)
                                            .put("quantity", qty.toInt()).put("description", "ثبت از اپ مهدیار")
                                            .put("unit_cost_toman", unitCost.toLongOrNull() ?: JSONObject.NULL))
                                }
                                name = ""; qty = ""; unitCost = ""; message = "گردش انبار ثبت شد."; refresh()
                            } catch (e: Exception) { message = e.message ?: "ثبت ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت ورود / خروج") }
            }
        }
        }
        if (role in setOf("owner", "branch_manager", "warehouse")) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("انتقال کالا بین شعب", fontWeight = FontWeight.Bold)
                    Text("مبدأ: شعبه " + branch)
                    OutlinedTextField(targetBranch, { targetBranch = it.normalizedDigits().filter(Char::isDigit) }, label = { Text("شماره شعبه مقصد (۱ تا ۹)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    if (items.length() > 0) {
                        Text("کالای قابل انتقال")
                        for (i in 0 until items.length()) {
                            val stock = items.optJSONObject(i) ?: continue
                            FilterChip(selected = transferItem == stock.optString("name"), onClick = { transferItem = stock.optString("name") }, label = { Text(stock.optString("name") + " • " + stock.optInt("quantity") + " " + stock.optString("unit")) })
                        }
                    }
                    OutlinedTextField(transferQuantity, { transferQuantity = it.normalizedDigits().filter(Char::isDigit) }, label = { Text("تعداد انتقال") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    Button(enabled = !busy && branch != null && targetBranch.toIntOrNull()?.let { it in 1..9 } == true && targetBranch.toIntOrNull() != branch.normalizedDigits().toIntOrNull() && transferItem.isNotBlank() && (transferQuantity.toIntOrNull() ?: 0) > 0, onClick = {
                        val from = branch ?: return@Button
                        val to = targetBranch.toIntOrNull() ?: return@Button
                        val selected = (0 until items.length()).mapNotNull { items.optJSONObject(it) }.firstOrNull { it.optString("name") == transferItem } ?: return@Button
                        busy = true
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { apiRequest(apiUrl, "/v1/inventory/transfers", "POST", token, JSONObject().put("source_branch_id", from).put("target_branch_id", to).put("item_name", transferItem).put("unit", selected.optString("unit")).put("quantity", transferQuantity.toInt()).put("description", "انتقال ثبت‌شده از اپ مهدیار")) }
                                transferQuantity = ""
                                message = "انتقال کالا با موفقیت ثبت شد."
                                refresh()
                            } catch (e: Exception) { message = e.message ?: "ثبت انتقال ناموفق بود." }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ثبت انتقال بین شعب") }
                    Text("آخرین انتقال‌های این شعبه", fontWeight = FontWeight.SemiBold)
                    for (i in 0 until transfers.length()) {
                        val transfer = transfers.optJSONObject(i) ?: continue
                        Text(transfer.optString("item_name") + " • " + transfer.optInt("quantity") + " " + transfer.optString("unit"))
                        Text("از شعبه " + transfer.optInt("source_branch_id") + " به شعبه " + transfer.optInt("target_branch_id"), style = MaterialTheme.typography.bodySmall)
                        Divider()
                    }
                }
            }
        }
    }
}

@Composable
private fun ReportsScreen(padding: PaddingValues, apiUrl: String, token: String) {
    val context = LocalContext.current
    var pendingExcelBytes by remember { mutableStateOf<ByteArray?>(null) }
    var pendingPdfBytes by remember { mutableStateOf<ByteArray?>(null) }
    var startDate by remember { mutableStateOf(LocalDate.now().withDayOfMonth(1).toString()) }
    var endDate by remember { mutableStateOf(LocalDate.now().toString()) }
    var branchFilter by remember { mutableStateOf("") }
    var report by remember { mutableStateOf(JSONObject()) }
    var loading by remember { mutableStateOf(false) }
    var exporting by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("بازه و شعبه را انتخاب و گزارش را دریافت کنید.") }
    val scope = rememberCoroutineScope()
    val savePdf = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/pdf")
    ) { uri ->
        if (uri != null) {
            try {
                val bytes = pendingPdfBytes
                if (bytes != null) {
                    context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    message = "گزارش PDF ذخیره شد."
                } else message = "محتوای PDF برای ذخیره موجود نیست."
            } catch (e: Exception) {
                message = e.message ?: "ذخیره PDF ناموفق بود."
            }
        } else message = "ذخیره PDF لغو شد."
    }
    val saveExcel = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    ) { uri ->
        if (uri != null) {
            try {
                val bytes = pendingExcelBytes
                if (bytes != null) {
                    context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    message = "فایل اکسل ذخیره شد و برای چاپ آماده است."
                } else message = "داده فایل برای ذخیره موجود نیست."
            } catch (e: Exception) {
                message = e.message ?: "ذخیره فایل ناموفق بود."
            }
        } else message = "ذخیره فایل لغو شد."
    }

    fun queryPath(extension: String): String {
        val branchQuery = branchFilter.normalizedDigits().toIntOrNull()?.let { "&branch_id=$it" }.orEmpty()
        return "/v1/reports/profit-loss$extension?start_date=$startDate&end_date=$endDate$branchQuery"
    }

    Column(Modifier.fillMaxSize().padding(padding).padding(18.dp).verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        ScreenHeading("گزارش‌های مدیریتی", "گزارش سود و زیان تفکیکی ۹ شعبه")
        Card(shape = RoundedCornerShape(18.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("بازه زمانی گزارش", fontWeight = FontWeight.SemiBold)
                OutlinedTextField(startDate, { startDate = it.trim() }, label = { Text("از تاریخ (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(endDate, { endDate = it.trim() }, label = { Text("تا تاریخ (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(
                    value = branchFilter,
                    onValueChange = { branchFilter = it.normalizedDigits() },
                    label = { Text("شماره شعبه (خالی = همه شعب مجاز)") },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true
                )
                val validRange = runCatching { !LocalDate.parse(endDate).isBefore(LocalDate.parse(startDate)) && java.time.temporal.ChronoUnit.DAYS.between(LocalDate.parse(startDate), LocalDate.parse(endDate)) <= 366 }.getOrDefault(false)
                Button(onClick = {
                    if (!validRange) {
                        message = "تاریخ‌ها معتبر نیستند یا بازه بیش از ۳۶۶ روز است."
                    } else if (branchFilter.isNotBlank() && (branchFilter.toIntOrNull() ?: 0) !in 1..9) {
                        message = "شماره شعبه باید بین ۱ تا ۹ باشد."
                    } else {
                        loading = true
                        scope.launch {
                            try {
                                report = withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, queryPath(""), accessToken = token)
                                }
                                message = "گزارش از سرور دریافت شد."
                            } catch (e: Exception) {
                                message = e.message ?: "دریافت گزارش ناموفق بود."
                            } finally { loading = false }
                        }
                    }
                }, enabled = !loading && !exporting && validRange, modifier = Modifier.fillMaxWidth()) {
                    Text(if (loading) "در حال دریافت…" else "دریافت گزارش")
                }
                OutlinedButton(onClick = {
                    if (branchFilter.isNotBlank() && (branchFilter.toIntOrNull() ?: 0) !in 1..9) {
                        message = "شماره شعبه باید بین ۱ تا ۹ باشد."
                    } else {
                        exporting = true
                        scope.launch {
                            try {
                                val bytes = withContext(Dispatchers.IO) {
                                    apiDownload(apiUrl, queryPath(".xlsx"), token)
                                }
                                pendingExcelBytes = bytes
                                saveExcel.launch("Mahdyar-Financial-$startDate-$endDate.xlsx")
                                message = "فایل آماده است؛ محل ذخیره را انتخاب کنید."
                            } catch (e: Exception) {
                                message = e.message ?: "خروجی اکسل ناموفق بود."
                            } finally { exporting = false }
                        }
                    }
                }, enabled = !loading && !exporting && validRange, modifier = Modifier.fillMaxWidth()) {
                    Text(if (exporting) "در حال ساخت فایل اکسل…" else "خروجی Excel برای چاپ")
                }
                OutlinedButton(onClick = {
                    if (report.length() == 0) {
                        message = "ابتدا گزارش را دریافت کنید."
                    } else {
                        try {
                            pendingPdfBytes = createFinancialReportPdf(report, startDate, endDate, branchFilter)
                            savePdf.launch("Mahdyar-Report-$startDate-$endDate.pdf")
                            message = "فایل PDF آماده ذخیره است."
                        } catch (e: Exception) {
                            message = e.message ?: "ساخت PDF ناموفق بود."
                        }
                    }
                }, enabled = !loading && !exporting && report.length() > 0, modifier = Modifier.fillMaxWidth()) {
                    Text("ذخیره گزارش رسمی PDF")
                }
                Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (report.length() > 0) {
                    Divider()
                    MetricCard("مجموع فروش", report.optLong("sales_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("مجموع هزینه", report.optLong("expenses_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("نتیجه خالص عملیاتی", report.optLong("net_result_toman").toString(), "فروش منهای هزینه ثبت‌شده", Modifier.fillMaxWidth())
                    Text("تفکیک روش پرداخت", fontWeight = FontWeight.Bold)
                    MetricCard("فروش نقدی", report.optLong("cash_sales_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("فروش کارت‌خوان", report.optLong("card_sales_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("هزینه نقدی", report.optLong("cash_expenses_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("هزینه کارت", report.optLong("card_expenses_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    Text("تطبیق گردش صندوق", fontWeight = FontWeight.Bold)
                    MetricCard("واریز صندوق", report.optLong("deposits_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("برداشت صندوق", report.optLong("withdrawals_toman").toString(), "تومان", Modifier.fillMaxWidth())
                    MetricCard("گردش خالص نقدی", report.optLong("cash_net_movement_toman").toString(), "نقدی + واریز − برداشت", Modifier.fillMaxWidth())
                    Text("تفکیک شعب", fontWeight = FontWeight.Bold)
                    val rows = report.optJSONArray("branches")
                    if (rows != null) {
                        for (index in 0 until rows.length()) {
                            val row = rows.getJSONObject(index)
                            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                                Column(Modifier.fillMaxWidth().padding(12.dp)) {
                                    Text(row.optString("branch_name"), fontWeight = FontWeight.Bold)
                                    Text("فروش: ${row.optLong("sales_toman")} تومان")
                                    Text("هزینه: ${row.optLong("expenses_toman")} تومان")
                                    Text("نتیجه: ${row.optLong("net_result_toman")} تومان")
                                }
                            }
                        }
                    }
                }
            }
        }
        Text("گزارش بر اساس فروش و هزینه‌های ثبت‌شده تهیه می‌شود. فایل Excel راست‌چین، تفکیک‌شده بر اساس شعب و با تنظیمات چاپ A4 افقی است.",
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}


@Composable
private fun AccountScreen(padding: PaddingValues, status: String, apiUrl: String, token: String, role: String, branches: List<BranchUi>, onLogout: () -> Unit) {
    val context = LocalContext.current
    Column(Modifier.fillMaxSize().padding(padding).padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        ScreenHeading("حساب و تنظیمات", "مدیریت حساب اختصاصی و اتصال")
        Card(shape = RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("وضعیت اتصال", fontWeight = FontWeight.Bold)
                Text(status, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(if (apiUrl.isBlank()) "آدرس سرور ثبت نشده" else apiUrl, style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("نسخه مهدیار: ${BuildConfig.VERSION_NAME} • کد ${BuildConfig.VERSION_CODE}",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Button(onClick = onLogout, modifier = Modifier.fillMaxWidth()) { Text("خروج امن از حساب") }
            }
        }
        if (role in setOf("owner", "branch_manager", "accountant")) {
            LedgerPanel(apiUrl, token, branches, role)
        }
        if (role == "owner") {
            Button(
                onClick = {
                    try { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(apiUrl.trimEnd('/') + "/owner/agent-hub"))) }
                    catch (_: Exception) { }
                },
                enabled = apiUrl.startsWith("https://") && token.isNotBlank(),
                modifier = Modifier.fillMaxWidth()
            ) { Text("ورود به مرکز فرماندهی ایجنت‌ها") }
            UserManagementPanel(apiUrl, token)
        }
        Text("نشست ورود به‌صورت رمزگذاری‌شده با Android Keystore روی همین گوشی نگهداری و هنگام خروج یا انقضای نشست پاک می‌شود.",
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}



@Composable
private fun LedgerPanel(apiUrl: String, token: String, branches: List<BranchUi>, role: String) {
    val scope = rememberCoroutineScope()
    var branchId by remember(branches) { mutableStateOf(branches.firstOrNull()?.number?.toString().orEmpty()) }
    var balance by remember { mutableStateOf(JSONObject()) }
    var journals by remember { mutableStateOf(org.json.JSONArray()) }
    var accounts by remember { mutableStateOf(org.json.JSONArray()) }
    var journalDate by remember { mutableStateOf(LocalDate.now().toString()) }
    var journalDescription by remember { mutableStateOf("") }
    var journalReference by remember { mutableStateOf("") }
    var debitAccountCode by remember { mutableStateOf("1000") }
    var creditAccountCode by remember { mutableStateOf("4000") }
    var journalAmount by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("برای مشاهده تراز آزمایشی، شعبه را انتخاب کنید.") }
    var busy by remember { mutableStateOf(false) }
    var closeStart by remember { mutableStateOf(LocalDate.now().withDayOfMonth(1).toString()) }
    var closeEnd by remember { mutableStateOf(LocalDate.now().toString()) }
    var closedPeriods by remember { mutableStateOf(org.json.JSONArray()) }
    var closeNote by remember { mutableStateOf("") }
    var terminalCode by remember { mutableStateOf("") }
    var bankStart by remember { mutableStateOf(LocalDate.now().withDayOfMonth(1).toString()) }
    var bankEnd by remember { mutableStateOf(LocalDate.now().toString()) }
    var bankStatement by remember { mutableStateOf("") }
    var bankReference by remember { mutableStateOf("") }
    var reconciliations by remember { mutableStateOf(org.json.JSONArray()) }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("دفتر کل و تراز آزمایشی", fontWeight = FontWeight.Bold)
            OutlinedTextField(branchId, { branchId = it.normalizedDigits().filter(Char::isDigit) }, label = { Text("شعبه مجاز شما") }, supportingText = { Text("فقط شعب تخصیص‌یافته به حساب شما قابل انتخاب است.") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Button(enabled = !busy && token.isNotBlank(), onClick = {
                val branch = branchId.toIntOrNull()
                if (branch == null || branches.none { it.number == branch }) { message = "این شعبه در دسترسی حساب شما نیست." } else {
                    busy = true
                    scope.launch {
                        try {
                            val data = withContext(Dispatchers.IO) {
                                Triple(
                                    apiRequest(apiUrl, "/v1/accounting/trial-balance?branch_id=" + branch, accessToken = token),
                                    apiRequest(apiUrl, "/v1/accounting/journals?branch_id=" + branch + "&limit=30", accessToken = token),
                                    apiRequest(apiUrl, "/v1/accounting/accounts", accessToken = token)
                                )
                            }
                            balance = data.first
                            journals = data.second.optJSONArray("journals") ?: org.json.JSONArray()
                            accounts = data.third.optJSONArray("accounts") ?: org.json.JSONArray()
                            message = if (balance.optBoolean("balanced")) "تراز آزمایشی متوازن است." else "هشدار: جمع بدهکار و بستانکار برابر نیست."
                        } catch (e: Exception) { message = e.message ?: "دریافت تراز ناموفق بود." }
                        finally { busy = false }
                    }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text(if (busy) "در حال دریافت…" else "دریافت تراز حساب‌ها") }
            Text(message, color = if (message.contains("هشدار")) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
            Divider()
            Text("ثبت سند دستی دوطرفه", fontWeight = FontWeight.Bold)
            Text("فقط برای اصلاحات مجاز؛ جمع بدهکار و بستانکار باید دقیقاً برابر باشد.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (accounts.length() > 0) {
                Text("کدهای حساب: " + (0 until accounts.length()).mapNotNull { accounts.optJSONObject(it) }
                    .joinToString(" • ") { it.optString("code") + " " + it.optString("name") },
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            OutlinedTextField(journalDate, { journalDate = it.normalizedDigits() },
                label = { Text("تاریخ سند (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(journalDescription, { journalDescription = it },
                label = { Text("شرح سند") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(journalReference, { journalReference = it },
                label = { Text("شماره مرجع (اختیاری)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(debitAccountCode, { debitAccountCode = it.normalizedDigits() },
                label = { Text("کد حساب بدهکار") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(creditAccountCode, { creditAccountCode = it.normalizedDigits() },
                label = { Text("کد حساب بستانکار") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(journalAmount, { journalAmount = it.normalizedDigits().filter(Char::isDigit) },
                label = { Text("مبلغ سند (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Button(enabled = !busy, onClick = {
                val branch = branchId.normalizedDigits().toIntOrNull()
                val amount = journalAmount.toLongOrNull()
                val validDate = runCatching { LocalDate.parse(journalDate); true }.getOrDefault(false)
                if (branch == null || branches.none { it.number == branch } ||
                    !validDate || journalDescription.trim().length < 3 || amount == null || amount <= 0 ||
                    debitAccountCode.isBlank() || creditAccountCode.isBlank() ||
                    debitAccountCode.trim() == creditAccountCode.trim()) {
                    message = "شعبه، تاریخ، شرح، دو کد حساب متفاوت و مبلغ معتبر را وارد کنید."
                } else {
                    scope.launch {
                        busy = true
                        try {
                            val result = withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/accounting/journals", "POST", token,
                                    JSONObject().put("branch_id", branch).put("entry_date", journalDate)
                                        .put("description", journalDescription.trim())
                                        .put("reference", journalReference.trim())
                                        .put("lines", org.json.JSONArray()
                                            .put(JSONObject().put("account_code", debitAccountCode.trim())
                                                .put("description", "بدهکار").put("debit_toman", amount).put("credit_toman", 0))
                                            .put(JSONObject().put("account_code", creditAccountCode.trim())
                                                .put("description", "بستانکار").put("debit_toman", 0).put("credit_toman", amount))))
                            }
                            message = "سند شماره " + result.optInt("id") + " با توازن کامل ثبت شد. برای تازه‌سازی تراز، دوباره دریافت تراز حساب‌ها را بزنید."
                            journalDescription = ""; journalReference = ""; journalAmount = ""
                        } catch (e: Exception) { message = e.message ?: "ثبت سند دستی ناموفق بود." }
                        finally { busy = false }
                    }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text("ثبت سند دوطرفه") }
            if (balance.has("accounts")) {
                MetricCard("جمع بدهکار", balance.optLong("total_debit_toman").toString(), "تومان", Modifier.fillMaxWidth())
                MetricCard("جمع بستانکار", balance.optLong("total_credit_toman").toString(), "تومان", Modifier.fillMaxWidth())
                val accounts = balance.optJSONArray("accounts") ?: org.json.JSONArray()
                for (i in 0 until accounts.length()) {
                    val item = accounts.optJSONObject(i) ?: continue
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(item.optString("code") + " • " + item.optString("name"), modifier = Modifier.weight(1f))
                        Text(item.optLong("balance_toman").toString() + " تومان")
                    }
                    Divider()
                }
                Text("آخرین اسناد دفتر روزنامه", fontWeight = FontWeight.SemiBold)
                if (journals.length() == 0) Text("سندی برای این شعبه ثبت نشده است.")
                for (i in 0 until journals.length()) {
                    val entry = journals.optJSONObject(i) ?: continue
                    Text(entry.optString("description"), fontWeight = FontWeight.Medium)
                    Text(entry.optString("entry_date") + " • " + entry.optString("reference"),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    val lines = entry.optJSONArray("lines") ?: org.json.JSONArray()
                    for (j in 0 until lines.length()) {
                        val line = lines.optJSONObject(j) ?: continue
                        Text(line.optString("account_code") + "  بدهکار: " + line.optLong("debit_toman") +
                            "  بستانکار: " + line.optLong("credit_toman"), style = MaterialTheme.typography.bodySmall)
                    }
                    Divider()
                }
            }
            Divider()
            Text("تطبیق کارت‌خوان و صورت‌حساب بانک", fontWeight = FontWeight.Bold)
            Text("مبلغ فروش کارت‌خوان ثبت‌شده در سامانه با مبلغ واریزی صورت‌حساب مقایسه می‌شود؛ اختلاف به‌صورت جداگانه نمایش داده خواهد شد.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            OutlinedTextField(terminalCode, { terminalCode = it },
                label = { Text("شناسه پایانه / کارت‌خوان") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(bankStart, { bankStart = it.normalizedDigits() },
                label = { Text("از تاریخ (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(bankEnd, { bankEnd = it.normalizedDigits() },
                label = { Text("تا تاریخ (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(bankStatement, { bankStatement = it.normalizedDigits().filter(Char::isDigit) },
                label = { Text("مبلغ واریزی طبق صورت‌حساب (تومان)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(bankReference, { bankReference = it },
                label = { Text("شماره پیگیری بانک (اختیاری)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Button(enabled = !busy && role in setOf("owner", "accountant"), onClick = {
                val branch = branchId.toIntOrNull()
                val amount = bankStatement.toLongOrNull()
                val valid = runCatching {
                    val start = LocalDate.parse(bankStart)
                    val end = LocalDate.parse(bankEnd)
                    !end.isBefore(start) && java.time.temporal.ChronoUnit.DAYS.between(start, end) <= 93
                }.getOrDefault(false)
                if (branch == null || branches.none { it.number == branch } ||
                    terminalCode.trim().length < 2 || amount == null || !valid) {
                    message = "شناسه پایانه، بازه حداکثر ۹۳ روزه و مبلغ معتبر وارد کنید."
                } else {
                    scope.launch {
                        busy = true
                        try {
                            val result = withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/accounting/bank-reconciliations", "POST", token,
                                    JSONObject().put("branch_id", branch).put("terminal_code", terminalCode.trim())
                                        .put("start_date", bankStart).put("end_date", bankEnd)
                                        .put("statement_toman", amount).put("reference", bankReference.trim()))
                            }
                            val difference = result.optLong("difference_toman")
                            message = if (difference == 0L) "تطبیق کارت‌خوان موفق بود؛ اختلاف صفر است."
                                else "تطبیق ثبت شد؛ اختلاف صورت‌حساب با فروش: $difference تومان."
                            bankStatement = ""; bankReference = ""
                        } catch (e: Exception) { message = e.message ?: "تطبیق کارت‌خوان ناموفق بود." }
                        finally { busy = false }
                    }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text("ثبت تطبیق کارت‌خوان") }
            Button(enabled = !busy && branchId.toIntOrNull() != null, onClick = {
                val branch = branchId.toIntOrNull() ?: return@Button
                scope.launch {
                    busy = true
                    try {
                        val result = withContext(Dispatchers.IO) {
                            apiRequest(apiUrl, "/v1/accounting/bank-reconciliations?branch_id=$branch", accessToken = token)
                        }
                        reconciliations = result.optJSONArray("reconciliations") ?: org.json.JSONArray()
                        message = "سوابق تطبیق کارت‌خوان دریافت شد."
                    } catch (e: Exception) { message = e.message ?: "دریافت سوابق تطبیق ناموفق بود." }
                    finally { busy = false }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text("نمایش سوابق تطبیق") }
            for (i in 0 until reconciliations.length()) {
                val row = reconciliations.optJSONObject(i) ?: continue
                Text(row.optString("terminal_code") + " • " + row.optString("start_date") +
                    " تا " + row.optString("end_date"), fontWeight = FontWeight.Medium)
                Text("فروش ثبت‌شده: " + row.optLong("expected_toman") + " • صورت‌حساب: " +
                    row.optLong("statement_toman") + " • اختلاف: " + row.optLong("difference_toman"),
                    style = MaterialTheme.typography.bodySmall)
            }
            Divider()
            Text("بستن دوره مالی", fontWeight = FontWeight.Bold)
            Text("پس از بستن، ثبت اسناد جدید در این بازه برای این شعبه مسدود می‌شود. این عملیات فقط برای مالک و حسابدار مجاز است.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            OutlinedTextField(closeStart, { closeStart = it.normalizedDigits() },
                label = { Text("شروع دوره (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(closeEnd, { closeEnd = it.normalizedDigits() },
                label = { Text("پایان دوره (YYYY-MM-DD)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(closeNote, { closeNote = it },
                label = { Text("یادداشت بستن دوره") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Button(enabled = !busy && role in setOf("owner", "accountant"), onClick = {
                val branch = branchId.toIntOrNull()
                val valid = runCatching {
                    val start = LocalDate.parse(closeStart)
                    val end = LocalDate.parse(closeEnd)
                    !end.isBefore(start)
                }.getOrDefault(false)
                if (branch == null || branches.none { it.number == branch } || !valid) {
                    message = "شعبه و بازه تاریخ معتبر وارد کنید."
                } else {
                    scope.launch {
                        busy = true
                        try {
                            val result = withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/accounting/period-closes", "POST", token,
                                    JSONObject().put("branch_id", branch).put("start_date", closeStart)
                                        .put("end_date", closeEnd).put("note", closeNote.trim()))
                            }
                            message = "دوره مالی بسته شد. جمع بدهکار و بستانکار: " +
                                result.optLong("total_debit_toman") + " تومان."
                            closeNote = ""
                        } catch (e: Exception) { message = e.message ?: "بستن دوره مالی ناموفق بود." }
                        finally { busy = false }
                    }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text("ثبت قطعی بستن دوره") }
            Button(enabled = !busy && branchId.toIntOrNull() != null, onClick = {
                val branch = branchId.toIntOrNull() ?: return@Button
                scope.launch {
                    busy = true
                    try {
                        val result = withContext(Dispatchers.IO) {
                            apiRequest(apiUrl, "/v1/accounting/period-closes?branch_id=$branch", accessToken = token)
                        }
                        closedPeriods = result.optJSONArray("periods") ?: org.json.JSONArray()
                        message = "سوابق دوره‌های بسته‌شده دریافت شد."
                    } catch (e: Exception) { message = e.message ?: "دریافت سوابق ناموفق بود." }
                    finally { busy = false }
                }
            }, modifier = Modifier.fillMaxWidth()) { Text("نمایش دوره‌های بسته‌شده") }
            for (i in 0 until closedPeriods.length()) {
                val period = closedPeriods.optJSONObject(i) ?: continue
                Text(period.optString("start_date") + " تا " + period.optString("end_date"),
                    fontWeight = FontWeight.Medium)
                Text("ثبت‌کننده: " + period.optString("closed_by") + " • " + period.optString("note"),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun UserManagementPanel(apiUrl: String, token: String) {
    val scope = rememberCoroutineScope()
    var users by remember { mutableStateOf(org.json.JSONArray()) }
    var username by remember { mutableStateOf("") }
    var initialPassword by remember { mutableStateOf("") }
    var role by remember { mutableStateOf("staff") }
    var branchIds by remember { mutableStateOf("1") }
    var message by remember { mutableStateOf("مدیریت حساب‌های اختصاصی کارکنان") }
    var busy by remember { mutableStateOf(false) }
    var resetUserId by remember { mutableStateOf("") }
    var resetPassword by remember { mutableStateOf("") }
    var editUserId by remember { mutableStateOf("") }
    var editRole by remember { mutableStateOf("staff") }
    var editBranches by remember { mutableStateOf("") }

    fun refresh() {
        scope.launch {
            busy = true
            try {
                users = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/auth/users", accessToken = token).optJSONArray("users") ?: org.json.JSONArray()
                }
                message = "فهرست کاربران به‌روز شد."
            } catch (e: Exception) { message = e.message ?: "دریافت کاربران ناموفق بود." }
            finally { busy = false }
        }
    }
    LaunchedEffect(token) { refresh() }

    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("مدیریت کارکنان و دسترسی‌ها", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                TextButton(onClick = { refresh() }, enabled = !busy) { Text("به‌روزرسانی") }
            }
            Text("ایجاد حساب شخصی، تخصیص نقش و شعبه، بازنشانی رمز و قطع دسترسی.",
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            OutlinedTextField(username, { username = it.trim() }, label = { Text("نام کاربری انگلیسی") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            OutlinedTextField(initialPassword, { initialPassword = it },
                label = { Text("رمز اولیه حداقل ۱۲ نویسه") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Text("نقش حساب", fontWeight = FontWeight.SemiBold)
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf("staff" to "کارمند", "branch_manager" to "مدیر شعبه",
                    "accountant" to "حسابدار", "warehouse" to "انباردار", "technician" to "تکنسین").forEach { item ->
                    FilterChip(selected = role == item.first, onClick = { role = item.first }, label = { Text(item.second) })
                }
            }
            OutlinedTextField(branchIds, { branchIds = it.normalizedDigits() },
                label = { Text("شماره شعب مجاز (مثلاً ۱،۳،۵)") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Button(enabled = !busy && username.length >= 3 && initialPassword.length >= 12 &&
                branchIds.split(Regex("[,،\\s]+")).all { it.toIntOrNull() in 1..9 } &&
                branchIds.split(Regex("[,،\\s]+")).distinct().size == branchIds.split(Regex("[,،\\s]+")).size,
                onClick = {
                    scope.launch {
                        busy = true
                        try {
                            val ids = org.json.JSONArray()
                            branchIds.split(Regex("[,،\\s]+")).filter { it.isNotBlank() }.forEach { ids.put(it.toInt()) }
                            withContext(Dispatchers.IO) {
                                apiRequest(apiUrl, "/v1/auth/users", "POST", token,
                                    JSONObject().put("username", username).put("password", initialPassword)
                                        .put("role", role).put("branch_ids", ids))
                            }
                            username = ""; initialPassword = ""
                            message = "حساب ساخته شد؛ کاربر در اولین ورود باید رمز را تغییر دهد."
                            refresh()
                        } catch (e: Exception) { message = e.message ?: "ساخت حساب ناموفق بود." }
                        finally { busy = false }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("ایجاد حساب کارمند") }
            Divider()
            Text(message, color = MaterialTheme.colorScheme.secondary)
            for (i in 0 until users.length()) {
                val user = users.optJSONObject(i) ?: continue
                if (user.optString("role") == "owner") continue
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                    Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(user.optString("username"), fontWeight = FontWeight.Bold)
                        val ids = user.optJSONArray("branch_ids")
                        val assigned = if (ids == null) "" else (0 until ids.length()).joinToString("،") { ids.optString(it) }
                        Text("نقش: ${user.optString("role")} • شعب: $assigned • ${if (user.optBoolean("is_active")) "فعال" else "غیرفعال"}")
                        if (editUserId == user.optString("id")) {
                            Text("ویرایش نقش و شعب مجاز", fontWeight = FontWeight.SemiBold)
                            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                listOf("staff" to "کارمند", "branch_manager" to "مدیر شعبه", "accountant" to "حسابدار", "warehouse" to "انباردار", "technician" to "تکنسین").forEach { item ->
                                    FilterChip(selected = editRole == item.first, onClick = { editRole = item.first }, label = { Text(item.second) })
                                }
                            }
                            OutlinedTextField(editBranches, { editBranches = it.normalizedDigits() },
                                label = { Text("شعب مجاز با ویرگول؛ مثال ۱،۳،۵") }, modifier = Modifier.fillMaxWidth())
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(enabled = !busy && editBranches.split(Regex("[,،\\s]+")).filter { it.isNotBlank() }.isNotEmpty() &&
                                    editBranches.split(Regex("[,،\\s]+")).filter { it.isNotBlank() }.all { (it.toIntOrNull() ?: 0) in 1..9 } &&
                                    editBranches.split(Regex("[,،\\s]+")).filter { it.isNotBlank() }.distinct().size == editBranches.split(Regex("[,،\\s]+")).filter { it.isNotBlank() }.size,
                                    onClick = {
                                        scope.launch {
                                            busy = true
                                            try {
                                                val ids = org.json.JSONArray()
                                                editBranches.split(Regex("[,،\\s]+")).filter { it.isNotBlank() }.forEach { ids.put(it.toInt()) }
                                                withContext(Dispatchers.IO) {
                                                    apiRequest(apiUrl, "/v1/auth/users/${user.optString("id")}", "PATCH", token,
                                                        JSONObject().put("role", editRole).put("branch_ids", ids))
                                                }
                                                editUserId = ""; message = "نقش و شعب مجاز به‌روزرسانی شد."; refresh()
                                            } catch (e: Exception) { message = e.message ?: "ویرایش دسترسی ناموفق بود." }
                                            finally { busy = false }
                                        }
                                    }) { Text("ذخیره دسترسی") }
                                TextButton(onClick = { editUserId = "" }) { Text("لغو") }
                            }
                        }
                        if (resetUserId == user.optString("id")) {
                            OutlinedTextField(resetPassword, { resetPassword = it },
                                label = { Text("رمز جدید حداقل ۱۲ نویسه") }, modifier = Modifier.fillMaxWidth())
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(enabled = resetPassword.length >= 12 && !busy, onClick = {
                                    scope.launch {
                                        busy = true
                                        try {
                                            withContext(Dispatchers.IO) {
                                                apiRequest(apiUrl, "/v1/auth/users/${user.optString("id")}/reset-password",
                                                    "POST", token, JSONObject().put("new_password", resetPassword))
                                            }
                                            resetUserId = ""; resetPassword = ""
                                            message = "رمز بازنشانی شد؛ تغییر رمز در ورود بعدی اجباری است."
                                            refresh()
                                        } catch (e: Exception) { message = e.message ?: "بازنشانی رمز ناموفق بود." }
                                        finally { busy = false }
                                    }
                                }) { Text("ثبت رمز جدید") }
                                TextButton(onClick = { resetUserId = ""; resetPassword = "" }) { Text("لغو") }
                            }
                        } else {
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                TextButton(onClick = {
                                    editUserId = user.optString("id")
                                    editRole = user.optString("role", "staff")
                                    editBranches = assigned
                                }) { Text("ویرایش نقش/شعب") }
                                TextButton(onClick = { resetUserId = user.optString("id"); resetPassword = "" }) {
                                    Text("بازنشانی رمز")
                                }
                                if (user.optBoolean("is_active")) {
                                    TextButton(onClick = {
                                        scope.launch {
                                            busy = true
                                            try {
                                                withContext(Dispatchers.IO) {
                                                    apiRequest(apiUrl, "/v1/auth/users/${user.optString("id")}/deactivate",
                                                        "PATCH", token, JSONObject())
                                                }
                                                message = "دسترسی کاربر قطع شد و نشست‌های فعال لغو شدند."
                                                refresh()
                                            } catch (e: Exception) { message = e.message ?: "قطع دسترسی ناموفق بود." }
                                            finally { busy = false }
                                        }
                                    }) { Text("قطع دسترسی", color = MaterialTheme.colorScheme.error) }
                                } else {
                                    TextButton(enabled = !busy, onClick = {
                                        scope.launch {
                                            busy = true
                                            try {
                                                withContext(Dispatchers.IO) {
                                                    apiRequest(apiUrl, "/v1/auth/users/${user.optString("id")}", "PATCH", token,
                                                        JSONObject().put("is_active", true))
                                                }
                                                message = "دسترسی کاربر دوباره فعال شد."
                                                refresh()
                                            } catch (e: Exception) { message = e.message ?: "فعال‌سازی مجدد ناموفق بود." }
                                            finally { busy = false }
                                        }
                                    }) { Text("فعال‌سازی مجدد") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ScreenHeading(title: String, subtitle: String) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text(title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text(subtitle, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}


@Composable
private fun CommunicationsScreen(
    padding: PaddingValues, apiUrl: String, token: String, role: String, branches: List<BranchUi>
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val phonePrefs = remember { context.getSharedPreferences("mahdyar", Context.MODE_PRIVATE) }
    var managerPhone by remember { mutableStateOf(phonePrefs.getString("manager_phone", "") ?: "") }
    var messages by remember { mutableStateOf(org.json.JSONArray()) }
    var pendingMessages by remember { mutableStateOf(PendingStaffMessageQueue.read(context)) }
    var notifications by remember { mutableStateOf(org.json.JSONArray()) }
    var announcements by remember { mutableStateOf(org.json.JSONArray()) }
    var announcementAudit by remember { mutableStateOf(JSONObject()) }
    var staffUsers by remember { mutableStateOf(org.json.JSONArray()) }
    var unread by remember { mutableIntStateOf(0) }
    var subject by remember { mutableStateOf("") }
    var body by remember { mutableStateOf("") }
    var branchId by remember { mutableStateOf(branches.firstOrNull()?.number?.toString() ?: "1") }
    var announcementTitle by remember { mutableStateOf("") }
    var announcementBody by remember { mutableStateOf("") }
    var announcementBranch by remember { mutableStateOf("0") }
    var directTarget by remember { mutableStateOf(JSONObject()) }
    var directTitle by remember { mutableStateOf("") }
    var directBody by remember { mutableStateOf("") }
    var showStaffPicker by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var selectedAttachmentMessageId by remember { mutableIntStateOf(-1) }
    var attachmentRows by remember { mutableStateOf(org.json.JSONArray()) }
    var pendingAttachmentBytes by remember { mutableStateOf<ByteArray?>(null) }
    var pendingAttachmentName by remember { mutableStateOf("mahdyar-attachment") }
    val saveAttachment = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/octet-stream")
    ) { uri ->
        if (uri != null) {
            try {
                pendingAttachmentBytes?.let { bytes ->
                    context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    status = "پیوست ذخیره شد."
                }
            } catch (e: Exception) { status = e.message ?: "ذخیره پیوست ناموفق بود." }
        } else status = "ذخیره پیوست لغو شد."
    }
    val pickAttachment = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument()
    ) { uri ->
        if (uri != null && selectedAttachmentMessageId > 0) {
            scope.launch {
                busy = true
                try {
                    val bytes = withContext(Dispatchers.IO) {
                        context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                            ?: throw IllegalStateException("خواندن فایل انتخاب‌شده ناموفق بود.")
                    }
                    if (bytes.isEmpty() || bytes.size > 5 * 1024 * 1024) {
                        throw IllegalStateException("حجم فایل باید حداکثر ۵ مگابایت باشد.")
                    }
                    val mime = context.contentResolver.getType(uri) ?: when {
                        uri.lastPathSegment?.endsWith(".pdf", true) == true -> "application/pdf"
                        uri.lastPathSegment?.endsWith(".jpg", true) == true ||
                            uri.lastPathSegment?.endsWith(".jpeg", true) == true -> "image/jpeg"
                        uri.lastPathSegment?.endsWith(".png", true) == true -> "image/png"
                        else -> "text/plain"
                    }
                    val filename = uri.lastPathSegment?.substringAfterLast('/')?.substringAfterLast(':')
                        ?.takeIf { it.isNotBlank() } ?: "attachment"
                    withContext(Dispatchers.IO) {
                        apiRequest(apiUrl, "/v1/internal/messages/$selectedAttachmentMessageId/attachments",
                            "POST", token, JSONObject().put("filename", filename)
                                .put("mime_type", mime)
                                .put("data_base64", android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP)))
                    }
                    attachmentRows = withContext(Dispatchers.IO) {
                        apiRequest(apiUrl, "/v1/internal/messages/$selectedAttachmentMessageId/attachments",
                            accessToken = token).optJSONArray("attachments") ?: org.json.JSONArray()
                    }
                    status = "پیوست با موفقیت به پیام اضافه شد."
                } catch (e: Exception) { status = e.message ?: "ارسال پیوست ناموفق بود." }
                finally { busy = false }
            }
        }
    }
    val isOwner = role == "owner"
    val announcementTargetTokens = announcementBranch.normalizedDigits()
        .split(Regex("[,،\\s]+")).filter { it.isNotBlank() }
    val announcementTargets = announcementTargetTokens.mapNotNull { it.toIntOrNull() }
    val validAnnouncementTargets = announcementTargetTokens.isNotEmpty() &&
        announcementTargets.size == announcementTargetTokens.size &&
        announcementTargets.distinct().size == announcementTargets.size &&
        (if (announcementTargets.contains(0)) announcementTargets == listOf(0)
         else announcementTargets.all { it in 1..9 })
    val branchName = branches.firstOrNull { it.number == (branchId.toIntOrNull() ?: -1) }?.title
        ?: branches.firstOrNull()?.title ?: "شعبه تخصیص‌یافته"

    fun refresh() {
        scope.launch {
            busy = true
            try {
                val syncOutcome = withContext(Dispatchers.IO) {
                    syncPendingStaffMessages(context, apiUrl, token)
                }
                pendingMessages = syncOutcome.second
                val data = withContext(Dispatchers.IO) {
                    val m = apiRequest(apiUrl, "/v1/internal/messages", accessToken = token)
                    val a = apiRequest(apiUrl, "/v1/announcements", accessToken = token)
                    val n = if (isOwner) apiRequest(apiUrl, "/v1/notifications", accessToken = token) else JSONObject()
                    val u = if (isOwner) apiRequest(apiUrl, "/v1/auth/users", accessToken = token) else JSONObject()
                    val contact = apiRequest(apiUrl, "/v1/manager-contact", accessToken = token)
                    arrayOf(m, a, n, u, contact)
                }
                messages = data[0].optJSONArray("messages") ?: org.json.JSONArray()
                announcements = data[1].optJSONArray("announcements") ?: org.json.JSONArray()
                notifications = data[2].optJSONArray("notifications") ?: org.json.JSONArray()
                unread = data[2].optInt("unread_count")
                staffUsers = data[3].optJSONArray("users") ?: org.json.JSONArray()
                val centralPhone = data[4].optString("phone_number")
                if (centralPhone.isNotBlank()) {
                    managerPhone = centralPhone
                    phonePrefs.edit().putString("manager_phone", centralPhone).apply()
                }
                status = if (syncOutcome.first > 0) "اطلاعات به‌روز شد؛ ${syncOutcome.first} پیام آفلاین ارسال شد." else "اطلاعات ارتباطات به‌روز شد"
            } catch (e: Exception) { status = e.message ?: "دریافت اطلاعات ناموفق بود" }
            finally { busy = false }
        }
    }

    fun loadAttachments(messageId: Int) {
        selectedAttachmentMessageId = messageId
        attachmentRows = org.json.JSONArray()
        scope.launch {
            try {
                attachmentRows = withContext(Dispatchers.IO) {
                    apiRequest(apiUrl, "/v1/internal/messages/$messageId/attachments",
                        accessToken = token).optJSONArray("attachments") ?: org.json.JSONArray()
                }
                status = if (attachmentRows.length() == 0) "برای این پیام پیوستی ثبت نشده است." else "فهرست پیوست‌ها دریافت شد."
            } catch (e: Exception) { status = e.message ?: "دریافت پیوست‌ها ناموفق بود." }
        }
    }

    fun downloadAttachment(messageId: Int, attachment: JSONObject) {
        scope.launch {
            busy = true
            try {
                val id = attachment.optInt("id")
                val bytes = withContext(Dispatchers.IO) {
                    apiDownload(apiUrl, "/v1/internal/messages/$messageId/attachments/$id", token)
                }
                pendingAttachmentBytes = bytes
                pendingAttachmentName = attachment.optString("filename", "attachment")
                saveAttachment.launch(pendingAttachmentName)
            } catch (e: Exception) { status = e.message ?: "دریافت فایل ناموفق بود." }
            finally { busy = false }
        }
    }

    LaunchedEffect(token) {
        refresh()
        while (token.isNotBlank()) {
            delay(60_000)
            refresh()
        }
    }

    val quickTemplates = listOf(
        "خرابی دستگاه" to "گزارش خرابی دستگاه\nنام دستگاه: \nشرح مشکل: \nاز چه زمانی: \nوضعیت فعلی: \nمیزان فوریت: فوری/عادی",
        "مشکل کارت‌خوان" to "گزارش مشکل کارت‌خوان\nشماره پایانه: \nشرح خطا: \nمبلغ/تراکنش مرتبط: \nزمان وقوع: ",
        "کمبود ملزومات" to "درخواست تأمین ملزومات\nنوع کالا: کاغذ/تونر/سایر\nموجودی فعلی: \nمقدار موردنیاز: \nمیزان فوریت: ",
        "گزارش پایان شیفت" to "گزارش پایان شیفت\nتعداد سفارش: \nفروش نقدی: \nفروش کارت‌خوان: \nهزینه‌ها: \nمغایرت صندوق: \nتوضیحات: ",
        "درخواست مرخصی" to "درخواست مرخصی\nتاریخ شروع: \nتاریخ پایان: \nعلت: \nفرد جایگزین پیشنهادی: ",
        "گزارش فوری" to "گزارش فوری\nموضوع: \nشرح اتفاق: \nاقدام انجام‌شده: \nکمک موردنیاز: "
    )

    Column(
        Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(if (isOwner) "مرکز فرمان ارتباطات" else "میز ارتباط مستقیم با مدیریت",
                    style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                Text(if (isOwner) "صندوق پیام، ابلاغیه گروهی و پیام خصوصی کارکنان"
                     else "حساب شما • $branchName", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            TextButton(onClick = { refresh() }, enabled = !busy) { Text("به‌روزرسانی") }
        }
        if (status.isNotBlank()) Text(status, color = MaterialTheme.colorScheme.secondary)
        if (!isOwner && pendingMessages.isNotEmpty()) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("صف امن پیام‌های ارسال‌نشده • ${pendingMessages.size}", fontWeight = FontWeight.Bold)
                    pendingMessages.forEach { item ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("${item.subject} • " + if (item.status == "conflict") "نیازمند بررسی" else "در انتظار اتصال",
                                modifier = Modifier.weight(1f))
                            TextButton(onClick = {
                                PendingStaffMessageQueue.remove(context, item.key)
                                pendingMessages = PendingStaffMessageQueue.read(context)
                            }) { Text("حذف") }
                        }
                    }
                    Text("متن و شناسه ارسال با رمزنگاری دستگاه محافظت می‌شوند؛ هر پیام با باز بودن صفحه ارتباطات یا مراجعه مجدد به آن، پس از اتصال و با همان کلید یکتا ارسال می‌شود.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    OutlinedButton(onClick = { refresh() }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                        Text("تلاش مجدد برای ارسال")
                    }
                }
            }
        }

        if (isOwner) {
            Card {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("صندوق هوشمند پیام‌های کارکنان • $unread خوانده‌نشده", fontWeight = FontWeight.Bold)
                    if (notifications.length() == 0) Text("اعلان جدیدی وجود ندارد.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    for (i in 0 until notifications.length()) {
                        val n = notifications.optJSONObject(i) ?: continue
                        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                Text(n.optString("title"), fontWeight = FontWeight.SemiBold)
                                val bName = branches.firstOrNull { it.number == n.optInt("branch_id") }?.title ?: "شعبه ${n.optInt("branch_id")}"
                                Text("$bName • پیام شماره ${n.optInt("message_id")}")
                                Text(n.optString("body"))
                                if (!n.optBoolean("is_read")) {
                                    TextButton(onClick = {
                                        scope.launch {
                                            try {
                                                withContext(Dispatchers.IO) {
                                                    apiRequest(apiUrl, "/v1/notifications/${n.optInt("id")}/read", "POST", token, JSONObject())
                                                }
                                                refresh()
                                            } catch (e: Exception) { status = e.message ?: "خطا" }
                                        }
                                    }) { Text("علامت‌گذاری به‌عنوان خوانده‌شده") }
                                }
                            }
                        }
                    }
                }
            }
            Card {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("شماره تماس مرکزی مدیریت", fontWeight = FontWeight.Bold)
                    OutlinedTextField(managerPhone, { managerPhone = it.normalizedDigits() }, label = { Text("شماره تماس با پیش‌شماره کشور") },
                        modifier = Modifier.fillMaxWidth(), singleLine = true)
                    OutlinedButton(enabled = !busy && managerPhone.any { it.isDigit() }, onClick = {
                        scope.launch {
                            busy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    apiRequest(apiUrl, "/v1/manager-contact", "PUT", token,
                                        JSONObject().put("phone_number", managerPhone.normalizedDigits().filter { it.isDigit() || it == '+' }))
                                }
                                phonePrefs.edit().putString("manager_phone", managerPhone).apply()
                                status = "شماره تماس مرکزی برای همه کارکنان ذخیره شد."
                            } catch (e: Exception) { status = e.message ?: "ذخیره شماره ناموفق بود" }
                            finally { busy = false }
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("ذخیره شماره تماس برای همه شعب") }
                }
            }
            Card {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("ابلاغیه یک‌طرفه گروهی", fontWeight = FontWeight.Bold)
                    Text("برای همه شعب یا چند شعبه منتخب؛ کارکنان فقط دریافت و تأیید می‌کنند.")
                    OutlinedTextField(announcementTitle, { announcementTitle = it }, label = { Text("عنوان ابلاغیه") }, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(announcementBody, { announcementBody = it }, label = { Text("متن ابلاغیه") }, modifier = Modifier.fillMaxWidth(), minLines = 3)
                    OutlinedTextField(announcementBranch, { announcementBranch = it.normalizedDigits() },
                        label = { Text("صفر = همه شعب؛ یا شماره‌ها مثل ۱،۳،۵") },
                        supportingText = { Text("ارسال گروهی فقط به شعب انتخاب‌شده انجام می‌شود.") },
                        modifier = Modifier.fillMaxWidth())
                    Button(enabled = !busy && announcementTitle.length >= 2 && announcementBody.length >= 2 && validAnnouncementTargets,
                        onClick = {
                            scope.launch {
                                busy = true
                                try {
                                    val selectedBranches = if (announcementTargets == listOf(0)) (1..9).toList() else announcementTargets
                                    withContext(Dispatchers.IO) {
                                        val ids = org.json.JSONArray()
                                        selectedBranches.forEach { ids.put(it) }
                                        apiRequest(apiUrl, "/v1/announcements/bulk", "POST", token,
                                            JSONObject().put("title", announcementTitle).put("body", announcementBody).put("branch_ids", ids))
                                    }
                                    announcementTitle = ""; announcementBody = ""
                                    status = "ابلاغیه برای ${selectedBranches.size} شعبه ثبت شد."
                                    refresh()
                                } catch (e: Exception) { status = e.message ?: "ثبت ابلاغیه ناموفق بود" }
                                finally { busy = false }
                            }
                        }) { Text("ارسال ابلاغیه گروهی") }
                }
            }
            Card {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("پیام یک‌طرفه و اختصاصی به یک کارمند", fontWeight = FontWeight.Bold)
                    val selectedName = directTarget.optString("username").ifBlank { "هنوز کارمندی انتخاب نشده" }
                    OutlinedButton(onClick = { showStaffPicker = true }, modifier = Modifier.fillMaxWidth()) {
                        Text("انتخاب کارمند: $selectedName")
                    }
                    OutlinedTextField(directTitle, { directTitle = it }, label = { Text("عنوان پیام خصوصی") }, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(directBody, { directBody = it }, label = { Text("متن پیام") }, modifier = Modifier.fillMaxWidth(), minLines = 3)
                    Button(enabled = !busy && directTarget.optString("id").isNotBlank() && directTitle.length >= 2 && directBody.length >= 2,
                        onClick = {
                            scope.launch {
                                busy = true
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/announcements/direct", "POST", token,
                                            JSONObject().put("user_id", directTarget.optString("id"))
                                                .put("title", directTitle).put("body", directBody))
                                    }
                                    directTitle = ""; directBody = ""; status = "پیام خصوصی برای کارمند ارسال شد."
                                    refresh()
                                } catch (e: Exception) { status = e.message ?: "ارسال پیام خصوصی ناموفق بود" }
                                finally { busy = false }
                            }
                        }) { Text("ارسال پیام مستقیم") }
                }
            }
            if (showStaffPicker) {
                AlertDialog(
                    onDismissRequest = { showStaffPicker = false },
                    title = { Text("انتخاب کارمند") },
                    text = {
                        Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            for (i in 0 until staffUsers.length()) {
                                val u = staffUsers.optJSONObject(i) ?: continue
                                if (!u.optBoolean("is_active") || u.optString("role") == "owner") continue
                                TextButton(onClick = { directTarget = u; showStaffPicker = false },
                                    modifier = Modifier.fillMaxWidth()) {
                                    val ids = u.optJSONArray("branch_ids")
                                    val branchText = if (ids == null) "" else (0 until ids.length()).joinToString("،") { ids.optString(it) }
                                    Text("${u.optString("username")}  •  شعبه $branchText")
                                }
                            }
                        }
                    },
                    confirmButton = { TextButton(onClick = { showStaffPicker = false }) { Text("بستن") } }
                )
            }
        } else {
            Card {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("تماس سریع با مدیریت", fontWeight = FontWeight.Bold)
                    OutlinedTextField(managerPhone, {
                        managerPhone = it
                        phonePrefs.edit().putString("manager_phone", it).apply()
                    }, label = { Text("شماره تماس مدیریت") }, supportingText = {
                        Text("شماره مرکزی از تنظیمات مدیر دریافت می‌شود؛ در صورت نیاز می‌توانید روی این گوشی اصلاح کنید.")
                    }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                    Button(enabled = managerPhone.any { it.isDigit() }, onClick = {
                        try {
                            context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:${managerPhone.normalizedDigits().trim()}")))
                        } catch (_: Exception) { status = "امکان بازکردن شماره‌گیر وجود ندارد." }
                    }, modifier = Modifier.fillMaxWidth()) { Text("☎ تماس با مدیریت") }
                    Text("شماره تماس روی همین گوشی ذخیره می‌شود؛ تماس با تأیید خود شما در شماره‌گیر انجام می‌شود.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Card {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("ارسال گزارش یا درخواست به مدیریت", fontWeight = FontWeight.Bold)
                    Text("میان‌برهای آماده برای ثبت سریع گزارش؛ متن را قبل از ارسال تکمیل کنید.",
                        color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
                    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        quickTemplates.forEach { template ->
                            OutlinedButton(onClick = { subject = template.first; body = template.second }) {
                                Text(template.first)
                            }
                        }
                    }
                    if (branches.size > 1) {
                        OutlinedTextField(branchId, { branchId = it.normalizedDigits() },
                            label = { Text("شماره شعبه ارسال‌کننده") }, modifier = Modifier.fillMaxWidth())
                    } else {
                        Text("ارسال از طرف: $branchName", color = MaterialTheme.colorScheme.secondary)
                    }
                    OutlinedTextField(subject, { subject = it }, label = { Text("موضوع گزارش") }, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(body, { body = it }, label = { Text("شرح گزارش / درخواست") },
                        modifier = Modifier.fillMaxWidth(), minLines = 5)
                    Button(enabled = !busy && subject.length >= 2 && body.length >= 2 &&
                        (branchId.toIntOrNull() ?: branches.firstOrNull()?.number ?: -1) in 1..9,
                        onClick = {
                            scope.launch {
                                busy = true
                                try {
                                    val requestKey = java.util.UUID.randomUUID().toString()
                                    val requestBranch = branchId.toIntOrNull() ?: branches.firstOrNull()?.number ?: 1
                                    val requestSubject = subject.trim()
                                    val requestBody = body.trim()
                                    try {
                                        withContext(Dispatchers.IO) {
                                            apiRequest(apiUrl, "/v1/internal/messages", "POST", token,
                                                JSONObject().put("branch_id", requestBranch)
                                                    .put("subject", requestSubject).put("body", requestBody),
                                                idempotencyKey = requestKey)
                                        }
                                        subject = ""; body = ""
                                        status = "گزارش شما همراه با نام شعبه برای مدیریت ارسال شد."
                                    } catch (e: Exception) {
                                        val retryable = e !is ApiHttpException || e.statusCode >= 500
                                        if (!retryable) throw e
                                        val pending = PendingStaffMessage(requestKey, requestBranch,
                                            requestSubject, requestBody, System.currentTimeMillis())
                                        withContext(Dispatchers.IO) { PendingStaffMessageQueue.enqueue(context, pending) }
                                        pendingMessages = PendingStaffMessageQueue.read(context)
                                        subject = ""; body = ""
                                        status = "اتصال برقرار نیست؛ پیام در صف امن رمزنگاری‌شده ذخیره شد و پس از اتصال دوباره ارسال می‌شود."
                                    }
                                    refresh()
                                } catch (e: Exception) { status = e.message ?: "ارسال پیام ناموفق بود" }
                                finally { busy = false }
                            }
                        }, modifier = Modifier.fillMaxWidth()) { Text("ارسال به مدیریت") }
                }
            }
        }

        Card {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(if (isOwner) "پیام‌ها و گزارش‌های دریافتی کارکنان" else "پیام‌های من و پاسخ مدیریت",
                    fontWeight = FontWeight.Bold)
                if (messages.length() == 0) Text("پیامی ثبت نشده است.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                for (i in 0 until messages.length()) {
                    val m = messages.optJSONObject(i) ?: continue
                    Divider()
                    Text(m.optString("subject"), fontWeight = FontWeight.SemiBold)
                    val branchText = m.optString("branch_name").ifBlank { "شعبه ${m.optInt("branch_id")}" }
                    Text("$branchText • ${m.optString("sender_username")} • ${m.optString("status")}",
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(m.optString("body"))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(enabled = !busy, onClick = {
                            selectedAttachmentMessageId = m.optInt("id")
                            pickAttachment.launch(arrayOf("application/pdf", "image/jpeg", "image/png", "text/plain"))
                        }, modifier = Modifier.weight(1f)) { Text("افزودن پیوست") }
                        TextButton(enabled = !busy, onClick = { loadAttachments(m.optInt("id")) },
                            modifier = Modifier.weight(1f)) { Text("نمایش پیوست‌ها") }
                    }
                    if (selectedAttachmentMessageId == m.optInt("id")) {
                        for (attachmentIndex in 0 until attachmentRows.length()) {
                            val attachment = attachmentRows.optJSONObject(attachmentIndex) ?: continue
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(attachment.optString("filename") + " • " +
                                    attachment.optLong("size_bytes") / 1024 + " KB",
                                    modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                                TextButton(enabled = !busy, onClick = {
                                    downloadAttachment(m.optInt("id"), attachment)
                                }) { Text("ذخیره") }
                            }
                        }
                    }
                    if (m.optString("reply").isNotBlank()) {
                        Text("پاسخ مدیریت: ${m.optString("reply")}", color = MaterialTheme.colorScheme.secondary)
                    }
                    if (isOwner && m.optString("status") != "answered") {
                        var replyDraft by remember(m.optInt("id")) { mutableStateOf("") }
                        OutlinedTextField(replyDraft, { replyDraft = it }, label = { Text("پاسخ به کارمند") }, modifier = Modifier.fillMaxWidth())
                        TextButton(enabled = replyDraft.length >= 2, onClick = {
                            scope.launch {
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/internal/messages/${m.optInt("id")}/reply", "POST", token,
                                            JSONObject().put("reply", replyDraft))
                                    }
                                    refresh()
                                } catch (e: Exception) { status = e.message ?: "ثبت پاسخ ناموفق بود" }
                            }
                        }) { Text("ثبت پاسخ") }
                    }
                }
            }
        }

        Card {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("ابلاغیه‌ها و پیام‌های مدیریت", fontWeight = FontWeight.Bold)
                if (announcements.length() == 0) Text("ابلاغیه‌ای وجود ندارد.")
                for (i in 0 until announcements.length()) {
                    val a = announcements.optJSONObject(i) ?: continue
                    Divider()
                    Text(a.optString("title"), fontWeight = FontWeight.SemiBold)
                    Text(a.optString("branch_name"))
                    Text(a.optString("body"))
                    if (isOwner) {
                        Text(if (a.optBoolean("direct")) "پیام اختصاصی ارسال‌شده" else "ابلاغیه منتشرشده",
                            color = MaterialTheme.colorScheme.secondary)
                        OutlinedButton(enabled = !busy, onClick = {
                            scope.launch {
                                try {
                                    val audit = withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/announcements/${a.optInt("id")}/status",
                                            accessToken = token)
                                    }
                                    announcementAudit = audit
                                } catch (e: Exception) { status = e.message ?: "گزارش تأیید ابلاغیه دریافت نشد." }
                            }
                        }) { Text("وضعیت دریافت و تأیید") }
                        if (announcementAudit.optInt("announcement_id") == a.optInt("id")) {
                            Text("تأییدشده: ${announcementAudit.optInt("acknowledged_count")} از ${announcementAudit.optInt("recipient_count")} • در انتظار: ${announcementAudit.optInt("pending_count")}",
                                color = MaterialTheme.colorScheme.secondary)
                            val deliveries = announcementAudit.optJSONArray("deliveries") ?: org.json.JSONArray()
                            for (j in 0 until deliveries.length()) {
                                val delivery = deliveries.optJSONObject(j) ?: continue
                                Text("${delivery.optString("username")} • ${delivery.optString("branch_names")} • " +
                                    if (delivery.optBoolean("acknowledged")) "تأیید کرده" else "در انتظار تأیید",
                                    style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    } else if (!a.optBoolean("acknowledged")) {
                        TextButton(onClick = {
                            scope.launch {
                                try {
                                    withContext(Dispatchers.IO) {
                                        apiRequest(apiUrl, "/v1/announcements/${a.optInt("id")}/ack", "POST", token, JSONObject())
                                    }
                                    refresh()
                                } catch (e: Exception) { status = e.message ?: "ثبت تأیید ناموفق بود" }
                            }
                        }) { Text("تأیید دریافت پیام") }
                    } else Text("دریافت تأیید شده است", color = MaterialTheme.colorScheme.secondary)
                }
            }
        }
    }
}
