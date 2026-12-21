package io.github.hypercar

// 已导入 HyperCar 底座的单一来源；仅在合并、测试确认新底座后更新，不随 APK 升号。
object UpstreamBase {
    const val VERSION = "0.1.0.669"
    const val CODE = 10765
    const val COMMIT = "886ae68b0e834d305e0c0bc0e2cbf5b8131253cb"
    const val REPO = "https://github.com/fw867/hypercar"

    // Source import and automated checks are complete; in-car acceptance is tracked separately.
    const val VALIDATION = "Alpha：构建与自动测试通过，待实车验收"
}
