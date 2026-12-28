package io.github.hypercar

// 已导入 HyperCar 底座的单一来源；仅在合并、测试确认新底座后更新，不随 APK 升号。
object UpstreamBase {
    const val VERSION = "0.1.0.728"
    const val CODE = 10825
    const val COMMIT = "d3cf81fd462c9966fe1bb6216ff1504cc5904c85"
    const val REPO = "https://github.com/fw867/hypercar"

    // Imported revision is distinct from in-car acceptance.
    const val VALIDATION = "Alpha：上游728整体合并待完整构建验证，未实车验收"
}
