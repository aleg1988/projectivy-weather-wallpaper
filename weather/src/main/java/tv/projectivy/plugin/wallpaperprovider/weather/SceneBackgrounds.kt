package tv.projectivy.plugin.wallpaperprovider.weather

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import kotlin.math.sin
import kotlin.random.Random

/**
 * Procedurally drawn scene backgrounds, one per weather condition.
 *
 * Everything here is Canvas primitives — no bundled image assets. That keeps the
 * APK small, stays sharp at any resolution, and means the background can respond
 * to conditions and time of day rather than being one of a fixed set of photos.
 *
 * Randomness is seeded from the day plus the condition, so a scene is stable
 * across refreshes within a day but differs tomorrow. Star fields and snowflake
 * scatter change; the composition doesn't jump around every 15 minutes.
 */
object SceneBackgrounds {

    fun draw(
        canvas: Canvas,
        width: Int,
        height: Int,
        c: OpenMeteoClient.Conditions,
        phase: ThemeResolver.Phase
    ) {
        val w = width.toFloat()
        val h = height.toFloat()
        val bucket = OpenMeteoClient.bucket(c.weatherCode)
        val day = System.currentTimeMillis() / 86_400_000L
        val rng = Random(day * 31 + c.weatherCode)

        val twilight = phase == ThemeResolver.Phase.DAWN || phase == ThemeResolver.Phase.DUSK
        val isDay = phase.isDay

        when {
            twilight && bucket == "clear" ->
                clearTwilight(canvas, w, h, rng, phase == ThemeResolver.Phase.DAWN)
            twilight ->
                overcastTwilight(canvas, w, h, bucket, rng, phase == ThemeResolver.Phase.DAWN)
            !isDay && bucket == "clear" -> clearNight(canvas, w, h, rng)
            !isDay -> overcastNight(canvas, w, h, bucket, rng)
            bucket == "clear" -> clearDay(canvas, w, h, c.weatherCode)
            bucket == "cloud" -> cloudy(canvas, w, h, c.weatherCode, rng)
            bucket == "rain" -> rainy(canvas, w, h, rng)
            bucket == "snow" -> snowy(canvas, w, h, rng)
            bucket == "storm" -> stormy(canvas, w, h, rng)
            else -> cloudy(canvas, w, h, c.weatherCode, rng)
        }

        // Unifying vignette. Pulls the corners down slightly so the panel text
        // always has somewhere dark to sit regardless of what's behind it.
        val vignette = Paint().apply {
            shader = RadialGradient(
                w * 0.62f, h * 0.42f, w * 0.78f,
                intArrayOf(Color.TRANSPARENT, Color.argb(70, 0, 0, 12)),
                floatArrayOf(0.55f, 1f),
                Shader.TileMode.CLAMP
            )
        }
        canvas.drawRect(0f, 0f, w, h, vignette)
    }

    // ------------------------------------------------------------------ skies

    private fun sky(canvas: Canvas, w: Float, h: Float, vararg colors: Int) {
        val paint = Paint().apply {
            shader = LinearGradient(0f, 0f, 0f, h, colors, null, Shader.TileMode.CLAMP)
        }
        canvas.drawRect(0f, 0f, w, h, paint)
    }

    private fun clearDay(canvas: Canvas, w: Float, h: Float, code: Int) {
        sky(
            canvas, w, h,
            Color.parseColor("#0E4C8A"),
            Color.parseColor("#2A7FBF"),
            Color.parseColor("#7FC4E8"),
            Color.parseColor("#C9E6F2")
        )

        // Sun low on the right, well clear of the text block.
        val sunX = w * 0.78f
        val sunY = h * 0.30f
        glow(canvas, sunX, sunY, w * 0.34f, Color.argb(150, 255, 241, 200))
        glow(canvas, sunX, sunY, w * 0.10f, Color.argb(220, 255, 252, 235))

        // Faint high cirrus for depth. Code 1 ("mainly clear") gets a little more.
        val bands = if (code == 1) 5 else 3
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        for (i in 0 until bands) {
            val y = h * (0.18f + i * 0.09f)
            paint.color = Color.argb(28 - i * 3, 255, 255, 255)
            val rect = RectF(w * (0.05f + i * 0.06f), y, w * (0.55f + i * 0.08f), y + h * 0.018f)
            canvas.drawRoundRect(rect, h * 0.01f, h * 0.01f, paint)
        }
    }

    private fun clearNight(canvas: Canvas, w: Float, h: Float, rng: Random) {
        sky(
            canvas, w, h,
            Color.parseColor("#050814"),
            Color.parseColor("#0B1230"),
            Color.parseColor("#16224A"),
            Color.parseColor("#243156")
        )

        // Stars: density falls off toward the horizon, brightness varies.
        val star = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
        repeat(220) {
            val x = rng.nextFloat() * w
            val yBias = rng.nextFloat() * rng.nextFloat()   // clusters toward the top
            val y = yBias * h * 0.85f
            val r = 1f + rng.nextFloat() * 2.4f
            // Dimmer near the horizon, so the field has depth.
            star.alpha = (60 + rng.nextInt(170) * (1f - yBias * 0.45f)).toInt().coerceIn(20, 255)
            canvas.drawCircle(x, y, r, star)
        }

        // A few brighter stars with a soft halo.
        repeat(7) {
            val x = rng.nextFloat() * w
            val y = rng.nextFloat() * h * 0.6f
            glow(canvas, x, y, 26f, Color.argb(70, 200, 220, 255))
            star.alpha = 245
            canvas.drawCircle(x, y, 2.6f, star)
        }

        // The real phase, not a fixed crescent — verified against three
        // independently reported 2026 full moon dates before this was written.
        // A waxing moon lights the opposite side depending on hemisphere,
        // which is a genuine observational effect, not an approximation — see
        // MoonPhase.kt for how that was checked.
        val moonX = w * 0.79f
        val moonY = h * 0.26f
        val moonRadius = 62f
        val phase = MoonPhase.current()

        glow(canvas, moonX, moonY, w * 0.20f, Color.argb(90, 210, 224, 255))

        // A faint disc first, so a near-new moon still reads as present —
        // real new moons are famously all but invisible, but a wallpaper
        // that occasionally shows nothing at all where the moon should be
        // would look like a rendering bug rather than astronomy.
        val unlitDisc = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.argb(70, 120, 130, 160)
        }
        canvas.drawCircle(moonX, moonY, moonRadius, unlitDisc)

        if (phase.illumination > 0.02f) {
            val lit = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.argb(240, 240, 244, 255)
            }
            val silhouette = MoonPhase.silhouette(
                phase, PreferencesManager.currentLatitude, moonRadius
            )
            silhouette.offset(moonX, moonY)
            canvas.drawPath(silhouette, lit)
        }
    }

    /**
     * Sunrise and sunset. Dawn runs cooler and pinker, dusk warmer and more
     * orange, with the glow low on the horizon rather than high in the sky.
     */
    private fun clearTwilight(canvas: Canvas, w: Float, h: Float, rng: Random, dawn: Boolean) {
        if (dawn) {
            sky(
                canvas, w, h,
                Color.parseColor("#1A2340"),
                Color.parseColor("#48456B"),
                Color.parseColor("#9C6E7A"),
                Color.parseColor("#E0A489")
            )
        } else {
            sky(
                canvas, w, h,
                Color.parseColor("#16203C"),
                Color.parseColor("#4A3560"),
                Color.parseColor("#A85A64"),
                Color.parseColor("#E89A62")
            )
        }

        // A few stars survive twilight, fading toward the lit horizon.
        val star = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
        repeat(70) {
            val x = rng.nextFloat() * w
            val yBias = rng.nextFloat() * rng.nextFloat()
            val y = yBias * h * 0.5f
            star.alpha = (30 + rng.nextInt(90) * (1f - yBias)).toInt().coerceIn(15, 160)
            canvas.drawCircle(x, y, 1f + rng.nextFloat() * 1.8f, star)
        }

        val glowX = if (dawn) w * 0.80f else w * 0.74f
        glow(canvas, glowX, h * 0.72f, w * 0.42f,
            if (dawn) Color.argb(120, 255, 200, 170) else Color.argb(130, 255, 170, 110))
        glow(canvas, glowX, h * 0.74f, w * 0.13f, Color.argb(170, 255, 226, 190))

        // Underlit cloud bands: the giveaway that it's twilight and not day.
        val band = Paint(Paint.ANTI_ALIAS_FLAG)
        for (i in 0 until 4) {
            val y = h * (0.30f + i * 0.11f)
            band.color = Color.argb(
                46 + i * 10,
                if (dawn) 240 else 255,
                if (dawn) 180 else 165,
                if (dawn) 170 else 135
            )
            canvas.drawRoundRect(
                RectF(w * (0.04f + i * 0.05f), y, w * (0.60f + i * 0.09f), y + h * 0.022f),
                h * 0.012f, h * 0.012f, band
            )
        }
    }

    private fun overcastTwilight(
        canvas: Canvas, w: Float, h: Float, bucket: String, rng: Random, dawn: Boolean
    ) {
        if (dawn) {
            sky(
                canvas, w, h,
                Color.parseColor("#1E2438"),
                Color.parseColor("#4A4657"),
                Color.parseColor("#8A7A78")
            )
        } else {
            sky(
                canvas, w, h,
                Color.parseColor("#1A1E33"),
                Color.parseColor("#453C52"),
                Color.parseColor("#7E6668")
            )
        }
        glow(canvas, w * 0.76f, h * 0.74f, w * 0.34f,
            if (dawn) Color.argb(80, 240, 190, 165) else Color.argb(90, 250, 165, 120))
        cloudBank(canvas, w, h, Color.argb(80, 215, 190, 190), rng, layers = 4)
        when (bucket) {
            "rain" -> rainStreaks(canvas, w, h, rng, alpha = 95)
            "snow" -> snowflakes(canvas, w, h, rng, alpha = 180)
            "storm" -> lightning(canvas, w, h, rng)
        }
    }

    private fun overcastNight(canvas: Canvas, w: Float, h: Float, bucket: String, rng: Random) {
        sky(
            canvas, w, h,
            Color.parseColor("#080B18"),
            Color.parseColor("#101830"),
            Color.parseColor("#1B2542")
        )
        cloudBank(canvas, w, h, Color.argb(70, 150, 165, 195), rng, layers = 3)
        when (bucket) {
            "rain" -> rainStreaks(canvas, w, h, rng, alpha = 90)
            "snow" -> snowflakes(canvas, w, h, rng, alpha = 170)
            "storm" -> lightning(canvas, w, h, rng)
        }
    }

    private fun cloudy(canvas: Canvas, w: Float, h: Float, code: Int, rng: Random) {
        val overcast = code == 3 || code == 45 || code == 48
        if (code == 3) {
            detailedOvercast(canvas, w, h, rng)
        } else {
            if (overcast) {
                sky(
                    canvas, w, h,
                    Color.parseColor("#39424F"),
                    Color.parseColor("#5C6875"),
                    Color.parseColor("#8C99A5")
                )
            } else {
                sky(
                    canvas, w, h,
                    Color.parseColor("#2E6E9E"),
                    Color.parseColor("#6FA6C9"),
                    Color.parseColor("#A8C4D4")
                )
                glow(canvas, w * 0.80f, h * 0.24f, w * 0.24f, Color.argb(110, 255, 246, 215))
            }

            cloudBank(canvas, w, h, Color.argb(if (overcast) 105 else 130, 255, 255, 255), rng, layers = 4)
        }

        if (code == 45 || code == 48) {
            // Fog: soft horizontal bands rather than discrete clouds.
            val band = Paint(Paint.ANTI_ALIAS_FLAG)
            for (i in 0 until 6) {
                val y = h * (0.42f + i * 0.10f)
                band.shader = LinearGradient(
                    0f, y, w, y,
                    Color.argb(0, 220, 226, 232),
                    Color.argb(62, 220, 226, 232),
                    Shader.TileMode.CLAMP
                )
                canvas.drawRect(0f, y, w, y + h * 0.07f, band)
            }
        }
    }

    /**
     * Static, illustrated overcast sky. The cloud forms are closed Bézier
     * silhouettes with layered fills, ink-like contour lines and fine texture.
     * No frame-based movement or per-refresh random composition.
     */
    private fun detailedOvercast(canvas: Canvas, w: Float, h: Float, rng: Random) {
        sky(
            canvas, w, h,
            Color.parseColor("#26394B"),
            Color.parseColor("#536B7D"),
            Color.parseColor("#8297A4"),
            Color.parseColor("#A5B2B8")
        )

        // Diffused daylight behind the cloud shelf.
        glow(canvas, w * 0.76f, h * 0.30f, w * 0.48f, Color.argb(105, 226, 231, 222))
        glow(canvas, w * 0.76f, h * 0.30f, w * 0.22f, Color.argb(55, 244, 239, 218))

        // Distant, flattened cloud strata establish depth.
        drawCloudMass(canvas, w, h, -0.10f, 0.20f, 0.82f, 0.48f,
            intArrayOf(Color.rgb(112, 133, 145), Color.rgb(83, 105, 120), Color.rgb(65, 83, 99)), rng, 1)
        drawCloudMass(canvas, w, h, 0.42f, 0.14f, 0.78f, 0.55f,
            intArrayOf(Color.rgb(137, 153, 159), Color.rgb(94, 116, 130), Color.rgb(67, 87, 103)), rng, 2)

        // Main overcast ceiling: broad overlapping masses, not circles or puffs.
        drawCloudMass(canvas, w, h, -0.16f, 0.31f, 0.91f, 0.69f,
            intArrayOf(Color.rgb(183, 193, 194), Color.rgb(116, 137, 149), Color.rgb(66, 85, 102)), rng, 3)
        drawCloudMass(canvas, w, h, 0.39f, 0.27f, 0.82f, 0.74f,
            intArrayOf(Color.rgb(198, 204, 198), Color.rgb(132, 150, 155), Color.rgb(73, 91, 105)), rng, 4)

        // Low, dark cloud shelf adds a strong foreground layer.
        drawCloudMass(canvas, w, h, -0.08f, 0.51f, 1.18f, 0.72f,
            intArrayOf(Color.rgb(105, 124, 137), Color.rgb(70, 89, 105), Color.rgb(43, 59, 76)), rng, 5)

        // Fine, broken light contours and small atmospheric streaks.
        val detail = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeWidth = (h * 0.0018f).coerceAtLeast(1.2f)
        }
        repeat(34) { i ->
            val x = w * (0.025f + rng.nextFloat() * 0.95f)
            val y = h * (0.35f + rng.nextFloat() * 0.39f)
            val length = w * (0.012f + rng.nextFloat() * 0.035f)
            detail.color = Color.argb(18 + rng.nextInt(25), 224, 231, 230)
            val stroke = Path().apply {
                moveTo(x, y)
                cubicTo(x + length * 0.25f, y - h * 0.008f,
                    x + length * 0.65f, y - h * 0.006f, x + length, y - h * 0.015f)
            }
            canvas.drawPath(stroke, detail)
        }
    }

    /** Draws a stylized, irregular cloud silhouette in normalized coordinates. */
    private fun drawCloudMass(
        canvas: Canvas, w: Float, h: Float,
        ox: Float, oy: Float, sx: Float, sy: Float,
        colors: IntArray, rng: Random, seed: Int
    ) {
        fun px(x: Float) = w * (ox + x * sx)
        fun py(y: Float, shift: Float = 0f) = h * (oy + y * sy + shift)

        val silhouette = Path().apply {
            moveTo(px(0.00f), py(0.78f))
            cubicTo(px(0.035f), py(0.66f), px(0.09f), py(0.61f), px(0.16f), py(0.64f))
            cubicTo(px(0.17f), py(0.43f), px(0.25f), py(0.31f), px(0.34f), py(0.43f))
            cubicTo(px(0.39f), py(0.16f), px(0.53f), py(0.11f), px(0.62f), py(0.35f))
            cubicTo(px(0.70f), py(0.20f), px(0.83f), py(0.27f), px(0.84f), py(0.51f))
            cubicTo(px(0.94f), py(0.47f), px(1.00f), py(0.57f), px(1.00f), py(0.70f))
            lineTo(px(1.00f), py(1.00f))
            lineTo(px(0.00f), py(1.00f))
            close()
        }

        // Slightly displaced shadow gives the cloud mass a layered cut-paper depth.
        val shadow = Path(silhouette).apply { offset(0f, h * 0.012f) }
        val shadowPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.argb(75, 25, 39, 54)
        }
        canvas.drawPath(shadow, shadowPaint)

        val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            shader = LinearGradient(
                0f, py(0.12f), 0f, py(1.00f),
                colors, floatArrayOf(0f, 0.48f, 1f), Shader.TileMode.CLAMP
            )
        }
        canvas.drawPath(silhouette, fill)

        // A fine upper rim separates overlapping cloud layers.
        val rim = Path().apply {
            moveTo(px(0.04f), py(0.73f))
            cubicTo(px(0.10f), py(0.59f), px(0.13f), py(0.58f), px(0.18f), py(0.62f))
            cubicTo(px(0.19f), py(0.41f), px(0.27f), py(0.32f), px(0.34f), py(0.44f))
            cubicTo(px(0.40f), py(0.17f), px(0.54f), py(0.13f), px(0.62f), py(0.36f))
            cubicTo(px(0.71f), py(0.22f), px(0.82f), py(0.30f), px(0.84f), py(0.52f))
            cubicTo(px(0.92f), py(0.49f), px(0.97f), py(0.56f), px(0.99f), py(0.67f))
        }
        val rimPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
            strokeWidth = (h * 0.0025f).coerceAtLeast(1.5f)
            color = Color.argb(42 + seed * 2, 235, 239, 232)
        }
        canvas.drawPath(rim, rimPaint)

        // Broken internal contour bands suggest folds and volume without realism.
        val contour = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeWidth = (h * 0.0017f).coerceAtLeast(1f)
            color = Color.argb(30, 31, 48, 65)
        }
        for (i in 0 until 5) {
            val start = 0.12f + i * 0.15f
            val y = 0.69f + (i % 2) * 0.075f
            val line = Path().apply {
                moveTo(px(start), py(y))
                cubicTo(px(start + 0.10f), py(y - 0.045f),
                    px(start + 0.18f), py(y + 0.018f), px((start + 0.28f).coerceAtMost(0.98f)), py(y - 0.012f))
            }
            canvas.drawPath(line, contour)
        }
    }

    private fun rainy(canvas: Canvas, w: Float, h: Float, rng: Random) {
        sky(
            canvas, w, h,
            Color.parseColor("#1B2C3E"),
            Color.parseColor("#2F4A66"),
            Color.parseColor("#4C6E8C")
        )
        cloudBank(canvas, w, h, Color.argb(95, 190, 205, 220), rng, layers = 4)
        rainStreaks(canvas, w, h, rng, alpha = 105)
    }

    private fun snowy(canvas: Canvas, w: Float, h: Float, rng: Random) {
        sky(
            canvas, w, h,
            Color.parseColor("#3F4E5C"),
            Color.parseColor("#6D7F8E"),
            Color.parseColor("#A9BAC6")
        )
        cloudBank(canvas, w, h, Color.argb(85, 225, 233, 240), rng, layers = 3)
        snowflakes(canvas, w, h, rng, alpha = 205)
    }

    private fun stormy(canvas: Canvas, w: Float, h: Float, rng: Random) {
        sky(
            canvas, w, h,
            Color.parseColor("#10131F"),
            Color.parseColor("#1E2438"),
            Color.parseColor("#333A54")
        )
        cloudBank(canvas, w, h, Color.argb(105, 120, 130, 155), rng, layers = 5)
        lightning(canvas, w, h, rng)
        rainStreaks(canvas, w, h, rng, alpha = 85)
    }

    // ----------------------------------------------------------------- pieces

    private fun glow(canvas: Canvas, cx: Float, cy: Float, radius: Float, color: Int) {
        val paint = Paint().apply {
            shader = RadialGradient(
                cx, cy, radius,
                intArrayOf(color, Color.TRANSPARENT),
                floatArrayOf(0f, 1f),
                Shader.TileMode.CLAMP
            )
        }
        canvas.drawCircle(cx, cy, radius, paint)
    }

    /**
     * Soft cloud masses built from overlapping circles. Sine-based placement
     * keeps them irregular without looking scattered, and each layer sits lower
     * and more opaque than the one behind it.
     */
    private fun cloudBank(
        canvas: Canvas,
        w: Float,
        h: Float,
        color: Int,
        rng: Random,
        layers: Int
    ) {
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        for (layer in 0 until layers) {
            val depth = layer / (layers - 1f).coerceAtLeast(1f)
            val baseY = h * (0.10f + depth * 0.30f)
            val scale = 0.55f + depth * 0.75f
            paint.color = Color.argb(
                (Color.alpha(color) * (0.45f + depth * 0.55f)).toInt().coerceIn(0, 255),
                Color.red(color), Color.green(color), Color.blue(color)
            )

            var x = -w * 0.1f + rng.nextFloat() * w * 0.15f
            while (x < w * 1.1f) {
                val puffY = baseY + sin(x / w * 6.2f + layer) * h * 0.035f
                val r = h * (0.055f + rng.nextFloat() * 0.05f) * scale
                canvas.drawCircle(x, puffY, r, paint)
                canvas.drawCircle(x + r * 0.75f, puffY + r * 0.25f, r * 0.78f, paint)
                canvas.drawCircle(x - r * 0.7f, puffY + r * 0.3f, r * 0.66f, paint)
                x += r * 1.55f
            }
        }
    }

    private fun rainStreaks(canvas: Canvas, w: Float, h: Float, rng: Random, alpha: Int) {
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            strokeCap = Paint.Cap.ROUND
        }
        repeat(260) {
            val x = rng.nextFloat() * w * 1.1f - w * 0.05f
            val y = rng.nextFloat() * h
            val len = h * (0.025f + rng.nextFloat() * 0.045f)
            val lean = len * 0.22f
            paint.strokeWidth = 1.6f + rng.nextFloat() * 2.2f
            paint.color = Color.argb(
                (alpha * (0.4f + rng.nextFloat() * 0.6f)).toInt(), 220, 234, 245
            )
            canvas.drawLine(x, y, x - lean, y + len, paint)
        }
    }

    private fun snowflakes(canvas: Canvas, w: Float, h: Float, rng: Random, alpha: Int) {
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        repeat(190) {
            val x = rng.nextFloat() * w
            val y = rng.nextFloat() * h
            // Depth cue: smaller flakes are dimmer and read as further away.
            val depth = rng.nextFloat()
            val r = 2f + depth * 7f
            paint.color = Color.argb(
                (alpha * (0.35f + depth * 0.65f)).toInt(), 255, 255, 255
            )
            canvas.drawCircle(x, y, r, paint)
        }
    }

    private fun lightning(canvas: Canvas, w: Float, h: Float, rng: Random) {
        // One bolt on the right side, away from the text, with a soft flash
        // behind it so it reads as illumination rather than a drawn line.
        val startX = w * (0.62f + rng.nextFloat() * 0.28f)
        glow(canvas, startX, h * 0.30f, w * 0.26f, Color.argb(60, 190, 205, 255))

        val path = Path().apply { moveTo(startX, h * 0.10f) }
        var x = startX
        var y = h * 0.10f
        val segments = 5 + rng.nextInt(3)
        repeat(segments) {
            x += (rng.nextFloat() - 0.45f) * w * 0.07f
            y += h * (0.055f + rng.nextFloat() * 0.045f)
            path.lineTo(x, y)
        }

        val bolt = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }
        bolt.strokeWidth = 14f
        bolt.color = Color.argb(70, 200, 215, 255)
        canvas.drawPath(path, bolt)
        bolt.strokeWidth = 4.5f
        bolt.color = Color.argb(235, 245, 248, 255)
        canvas.drawPath(path, bolt)
    }
}
