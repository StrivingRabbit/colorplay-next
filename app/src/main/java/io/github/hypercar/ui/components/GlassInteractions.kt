package io.github.hypercar.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.IndicationNodeFactory
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.interaction.PressInteraction
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.ContentDrawScope
import androidx.compose.ui.node.DelegatableNode
import androidx.compose.ui.node.DrawModifierNode
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

/** Soft material wash plus a touch-local reflection, without a Material ripple. */
object GlassPressIndication : IndicationNodeFactory {
    override fun equals(other: Any?): Boolean = other === this
    override fun hashCode(): Int = 1491
    override fun create(interactionSource: InteractionSource): DelegatableNode = GlassPressNode(interactionSource)
}

private class GlassPressNode(private val source: InteractionSource) : Modifier.Node(), DrawModifierNode {
    private val alpha = Animatable(0f)
    private var pressPosition = Offset.Unspecified
    override fun onAttach() {
        coroutineScope.launch {
            val presses = mutableSetOf<PressInteraction.Press>()
            source.interactions.collectLatest { interaction ->
                when (interaction) {
                    is PressInteraction.Press -> {
                        pressPosition = interaction.pressPosition
                        presses.add(interaction)
                    }
                    is PressInteraction.Release -> presses.remove(interaction.press)
                    is PressInteraction.Cancel -> presses.remove(interaction.press)
                }
                alpha.animateTo(if (presses.isNotEmpty()) 0.065f else 0f, tween(100))
            }
        }
    }
    override fun ContentDrawScope.draw() {
        drawContent()
        val radius = minOf(24.dp.toPx(), size.minDimension / 2f)
        val opacity = alpha.value
        if (opacity <= 0f || size.minDimension <= 0f) return
        // Independent approximation of MeiloX's broad wash + local press light; no copied shader.
        drawRoundRect(Color.White.copy(alpha = opacity * 0.45f), cornerRadius = CornerRadius(radius, radius))
        val position = if (pressPosition == Offset.Unspecified) center else Offset(
            pressPosition.x.coerceIn(0f, size.width), pressPosition.y.coerceIn(0f, size.height))
        clipRect {
            drawRoundRect(
                brush = Brush.radialGradient(
                    listOf(Color.White.copy(alpha = opacity * 1.8f), Color.Transparent),
                    center = position,
                    radius = minOf(size.maxDimension, 140.dp.toPx()).coerceAtLeast(1f),
                ),
                cornerRadius = CornerRadius(radius, radius),
            )
        }
    }
}
