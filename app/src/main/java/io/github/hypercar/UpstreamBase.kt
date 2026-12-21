package io.github.hypercar

// 已导入 HyperCar 底座的单一来源；仅在合并、测试确认新底座后更新，不随 APK 升号。
object UpstreamBase {
    const val VERSION = "0.1.0.709"
    const val CODE = 10805
    const val COMMIT = "569c4034270e482e74b0962d64a182d02a855f4b"
    const val REPO = "https://github.com/fw867/hypercar"

    // Imported revision is distinct from in-car acceptance.
    const val VALIDATION = "Alpha：待完整验证，未实车验收"
}
