package tv.projectivy.plugin.wallpaperprovider.weather

import android.content.Context
import android.util.Log
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets
import java.util.concurrent.Executors

/**
 * Sends the currently selected Projectivy location to the user's wallpaper VPS.
 * The token is injected at build time; it is never committed to the repository.
 */
object LocationSyncClient {
    private const val TAG = "LocationSync"
    private const val ENDPOINT = "http://92.5.105.14/api/location"
    private val executor = Executors.newSingleThreadExecutor()
    @Volatile private var lastSuccessfulPayload: String? = null

    fun sync(context: Context, label: String, latitude: Double, longitude: Double) {
        val token = BuildConfig.LOCATION_SYNC_TOKEN
        if (token.isBlank()) {
            Log.w(TAG, "Sync skipped: LOCATION_SYNC_TOKEN is not configured in this build")
            return
        }
        if (!latitude.isFinite() || latitude !in -90.0..90.0 ||
            !longitude.isFinite() || longitude !in -180.0..180.0) {
            Log.w(TAG, "Sync skipped: invalid coordinates")
            return
        }

        val payload = JSONObject().apply {
            put("label", label.take(100))
            put("latitude", latitude)
            put("longitude", longitude)
        }.toString()

        if (payload == lastSuccessfulPayload) return

        executor.execute {
            var connection: HttpURLConnection? = null
            try {
                connection = (URL(ENDPOINT).openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 7000
                    readTimeout = 7000
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json; charset=utf-8")
                    setRequestProperty("X-Location-Token", token)
                }
                connection.outputStream.use {
                    it.write(payload.toByteArray(StandardCharsets.UTF_8))
                }
                val code = connection.responseCode
                if (code in 200..299) {
                    lastSuccessfulPayload = payload
                    Log.i(TAG, "Location synced: $label ($latitude, $longitude)")
                } else {
                    Log.w(TAG, "Location sync rejected by server: HTTP $code")
                }
            } catch (e: Exception) {
                Log.w(TAG, "Location sync failed: ${e.message}")
            } finally {
                connection?.disconnect()
            }
        }
    }
}
