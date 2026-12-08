package io.github.hypercar.ui.screens

import android.util.Log
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.onNodeWithTag
import com.kyant.backdrop.backdrops.rememberLayerBackdrop
import io.github.hypercar.ui.components.GlassStatusStrip
import io.github.hypercar.ui.components.LiquidBottomTabs
import io.github.hypercar.ui.components.LiquidTabItem
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.swipeDown
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performClick
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import io.github.hypercar.core.SessionSnapshot
import io.github.hypercar.perm.PermissionSummary
import io.github.hypercar.session.StartupReadiness
import io.github.hypercar.settings.SettingsStore
import io.github.hypercar.ui.theme.HyperCarTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class HomeScrollTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()
    private val scrollable = SemanticsMatcher.keyIsDefined(SemanticsProperties.VerticalScrollAxisRange)
    private var navigationLeft = 0
    private var navigationRight = 0

    private fun home(
        width: Int,
        height: Int,
        fontScale: Float = 1f,
        ready: Boolean = true,
        readiness: androidx.compose.runtime.MutableState<Boolean> = mutableStateOf(ready),
    ): androidx.compose.runtime.MutableState<Float> {
        val scale = mutableStateOf(fontScale)
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        SettingsStore.init(context)
        SettingsStore.headUnitProfileId = "generic"
        SettingsStore.autoConnect = false
        compose.runOnUiThread { compose.activity.enableEdgeToEdge() }
        compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(1f, scale.value)) {
                HyperCarTheme {
                    navigationLeft = WindowInsets.navigationBars.getLeft(LocalDensity.current, LocalLayoutDirection.current)
                    navigationRight = WindowInsets.navigationBars.getRight(LocalDensity.current, LocalLayoutDirection.current)
                    Box(Modifier.requiredSize(width.dp, height.dp).testTag("homeHost")) {
                        HomeScreen(
                            startup = StartupReadiness(source = if (readiness.value) "system_carlife" else null),
                            onRefreshSetup = {}, snapshot = SessionSnapshot(shizukuReady = true),
                            onStart = {}, onStop = {}, onToggleAutoConnect = {}, onMakeDiscoverable = null,
                            onRequestDegradedPermission = {},
                            permissions = PermissionSummary(true, true, false, true, true, true, true,
                                optionalDismissed = true, autostart = true, notificationAccess = true),
                            locationServiceOn = true, onRequestPermission = {}, onRequestAllPermissions = {},
                            onOpenOverlay = {}, onBatteryOptimization = {}, onAutostart = {},
                            onOpenShizukuSettings = {},
                        )
                        GlassStatusStrip(SessionSnapshot().link, Modifier.align(Alignment.TopCenter))
                        LiquidBottomTabs(
                            items = listOf("首页", "设置", "日志", "关于").map {
                                LiquidTabItem(it, Icons.Default.Home)
                            },
                            selectedIndex = 0, onSelected = {}, backdrop = rememberLayerBackdrop(),
                            modifier = Modifier.align(Alignment.BottomCenter).testTag("bottomChrome")
                                .navigationBarsPadding().padding(horizontal = 20.dp, vertical = 12.dp),
                        )
                    }
                }
            }
        }
        compose.waitForIdle()
        return scale
    }

    private fun ranges(): List<Pair<Float, Float>> = compose.onAllNodes(scrollable).fetchSemanticsNodes().map {
        val range = it.config[SemanticsProperties.VerticalScrollAxisRange]
        range.value() to range.maxValue()
    }

    private fun text(@androidx.annotation.StringRes id: Int) =
        InstrumentationRegistry.getInstrumentation().targetContext.getString(id)

    private fun verifyScrolling(expectOverflow: Boolean, columns: Int = 1,
        footer: Int = io.github.hypercar.R.string.phone_show_first_time_connection_steps) {
        val before = ranges()
        Log.i("HomeScrollTest", "before=$before")
        assertEquals(columns, before.size)
        assertEquals(expectOverflow, before.any { it.second > 0 })
        val chrome = compose.onNodeWithTag("bottomChrome").fetchSemanticsNode().boundsInRoot
        val header = compose.onNodeWithText("ColorPlay Next ${io.github.hypercar.BuildConfig.VERSION_NAME}")
            .fetchSemanticsNode().boundsInRoot
        val host = compose.onNodeWithTag("homeHost").fetchSemanticsNode().boundsInRoot
        Log.i("HomeScrollTest", "navigationLeft=$navigationLeft navigationRight=$navigationRight")
        compose.onAllNodes(scrollable).fetchSemanticsNodes().forEach {
            assertTrue("视口不得进入左侧导航栏", it.boundsInRoot.left >= host.left + navigationLeft)
            assertTrue("视口不得进入右侧导航栏", it.boundsInRoot.right <= host.right - navigationRight)
            assertTrue("滚动视口不得被标题遮挡", it.boundsInRoot.top >= header.bottom)
            assertTrue("滚动视口不得被底栏遮挡", it.boundsInRoot.bottom <= chrome.top)
        }
        repeat(columns) { index ->
            compose.onAllNodes(scrollable)[index].performTouchInput { swipeUp() }
        }
        compose.waitForIdle()
        val after = ranges()
        Log.i("HomeScrollTest", "after=$after")
        if (expectOverflow) assertTrue(after.any { it.first > 0 })
        else {
            after.forEach { assertEquals(0f, it.first, 0f) }
            val title = compose.onNodeWithText(text(io.github.hypercar.R.string.phone_manual_connection)).fetchSemanticsNode().boundsInRoot
            compose.onAllNodes(scrollable)[0].performTouchInput { swipeDown() }
            compose.waitForIdle()
            assertEquals(title, compose.onNodeWithText(text(io.github.hypercar.R.string.phone_manual_connection)).fetchSemanticsNode().boundsInRoot)
        }
        // Upstream 656+: the collapsed guide ends in a toggle; expanded content ends in the profile link.
        val last = compose.onNodeWithText(text(footer))
        last.performScrollTo().assertIsDisplayed()
        val bounds = last.fetchSemanticsNode().boundsInRoot
        assertTrue("末尾入口必须完整可见", compose.onAllNodes(scrollable).fetchSemanticsNodes().any {
            it.boundsInRoot.contains(bounds.topLeft) && it.boundsInRoot.contains(bounds.bottomRight - androidx.compose.ui.geometry.Offset(0.5f, 0.5f))
        })
    }

    // Use headroom for the device's physical navigation insets/font metrics. At 915px the
    // unchanged 0.3.3 baseline also overflows by 2px on the 1080x2220 / 440dpi emulator.
    // Keep exact zero-range assertions; do not hide real overflow behind a tolerance.
    @Test fun fittingPortraitDoesNotMove() { home(412, 960); verifyScrolling(false) }
    @Test fun expandedGuideStillReachesItsFinalProfileLink() {
        home(360, 640)
        compose.onNodeWithText(text(io.github.hypercar.R.string.phone_show_first_time_connection_steps))
            .performScrollTo().performClick()
        compose.waitForIdle()
        verifyScrolling(true, footer = io.github.hypercar.R.string.phone_guide_open_profiles)
    }
    @Test fun growingAndShrinkingContentUpdatesScrollRange() {
        val scale = home(412, 960)
        verifyScrolling(false)
        compose.runOnIdle { scale.value = 1.8f }
        verifyScrolling(true)
        compose.runOnIdle { scale.value = 1f }
        verifyScrolling(false)
    }
    @Test fun showingAndHidingSetupUpdatesScrollRange() {
        val ready = mutableStateOf(true)
        home(412, 960, readiness = ready)
        verifyScrolling(false)
        compose.runOnIdle { ready.value = false }
        verifyScrolling(true)
        compose.runOnIdle { ready.value = true }
        verifyScrolling(false)
    }
    @Test fun smallPortraitStillScrolls() { home(360, 640); verifyScrolling(true) }
    @Test fun largeFontStillScrolls() { home(412, 915, fontScale = 1.8f); verifyScrolling(true) }
    @Test fun setupStillScrolls() { home(412, 700, ready = false); verifyScrolling(true) }
    @Test fun fittingLandscapeDoesNotMove() { home(1000, 800); verifyScrolling(false, 2) }
    @Test fun shortLandscapeStillScrolls() { home(915, 412); verifyScrolling(true, 2) }
}
