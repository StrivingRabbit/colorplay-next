package io.github.hypercar.ui.screens

import android.graphics.Bitmap
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import com.kyant.backdrop.backdrops.layerBackdrop
import com.kyant.backdrop.backdrops.rememberLayerBackdrop
import io.github.hypercar.settings.AppThemeMode
import io.github.hypercar.ui.components.CapsuleButton
import io.github.hypercar.ui.components.GlassPanel
import io.github.hypercar.ui.components.GlassSwitch
import io.github.hypercar.ui.components.LocalLiquidBackdrop
import io.github.hypercar.ui.theme.HyperCarBackground
import io.github.hypercar.ui.theme.HyperCarTheme
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/** Real hardware-backed Backdrop rendering; screenshots are inspection evidence, not golden approval. */
class GlassRenderingTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    private fun assertBrightText(tag: String) {
        val pixels = compose.onNodeWithTag(tag).captureToImage().toPixelMap()
        var bright = 0
        // Only inspect the text area: reflected contour pixels must not satisfy this assertion.
        for (y in pixels.height / 4 until pixels.height * 3 / 4) {
            for (x in pixels.width / 4 until pixels.width * 3 / 4) {
                val c = pixels[x, y]
                if (c.red > 0.85f && c.green > 0.85f && c.blue > 0.85f) bright++
            }
        }
        assertTrue("$tag must have visible bright foreground text", bright > 20)
    }

    @Test fun lightDarkLightRenderingAndControls() {
        val mode = mutableStateOf(AppThemeMode.Light)
        val checked = mutableStateOf(false)
        var clicks = 0
        compose.setContent {
            HyperCarTheme(mode = mode.value) {
                val backdrop = rememberLayerBackdrop()
                CompositionLocalProvider(LocalLiquidBackdrop provides backdrop) {
                    Box(Modifier.fillMaxSize().testTag("glassPreview")) {
                        HyperCarBackground(Modifier.layerBackdrop(backdrop))
                        Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(20.dp)) {
                            Text("ColorPlay Next · 玻璃材质", color = MaterialTheme.colorScheme.onBackground,
                                style = MaterialTheme.typography.headlineSmall)
                            GlassPanel(Modifier.fillMaxWidth()) {
                                Text("真实背景采样 · 清晰前景", color = MaterialTheme.colorScheme.onSurface,
                                    style = MaterialTheme.typography.titleLarge)
                                Text("柔和磨砂 / 边缘折射 / 方向反光", color = MaterialTheme.colorScheme.onSurfaceVariant)
                                GlassSwitch(checked.value, { checked.value = it }, Modifier.testTag("switch"))
                                CapsuleButton("连接车机", { clicks++ }, Modifier.fillMaxWidth().testTag("connect"),
                                    containerColor = androidx.compose.ui.graphics.Color(0xFF1265E8))
                            }
                            GlassPanel(Modifier.fillMaxWidth()) {
                                Text("保持交互与无障碍语义", color = MaterialTheme.colorScheme.onSurface)
                                CapsuleButton("次要操作", { clicks++ }, Modifier.fillMaxWidth().testTag("secondary"), filled = false)
                                CapsuleButton("不可用", { clicks++ }, Modifier.fillMaxWidth().testTag("disabled"), enabled = false)
                            }
                        }
                    }
                }
            }
        }
        compose.onNodeWithTag("switch").assertIsOff().performClick().assertIsOn()
        compose.onNodeWithTag("connect").assertIsEnabled().performClick()
        compose.onNodeWithTag("disabled").assertIsNotEnabled().performClick()
        compose.runOnIdle { assertEquals(1, clicks) }
        for ((name, theme) in listOf("light" to AppThemeMode.Light, "dark" to AppThemeMode.Dark,
            "light-return" to AppThemeMode.Light)) {
            compose.runOnIdle { mode.value = theme }
            compose.waitForIdle()
            compose.onNodeWithTag("switch").assertIsOn()
            assertBrightText("connect")
            if (theme == AppThemeMode.Dark) {
                assertBrightText("secondary")
                val disabled = compose.onNodeWithTag("disabled").captureToImage().toPixelMap()
                assertTrue("Dark disabled surface must not retain the light-theme fill",
                    disabled[disabled.width / 6, disabled.height / 2].luminance() < 0.30f)
            }
            val bitmap = compose.onNodeWithTag("glassPreview").captureToImage().asAndroidBitmap()
            val directory = requireNotNull(compose.activity.getExternalFilesDir("glass-validation"))
            File(directory, "colorplay-next-glass-$name.png").outputStream().use {
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)
            }
        }
    }
}
