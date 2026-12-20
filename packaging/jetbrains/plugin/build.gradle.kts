# 最小可编译的 IntelliJ 插件骨架：把 svrefactor LSP 服务器注册进 JetBrains IDE。
# 所有重构逻辑在 Python 端 (SystemVerilogStudio-lsp)，此插件只负责"接入"。

rootProject.name = "svrefactor-ij"

plugins {
    id("org.jetbrains.intellij") version "1.17.4"
}

intellij {
    version.set("2023.2")
    plugins.set(listOf("com.redhat.devtools.lsp4ij"))
}

group = "com.workbuddy"
version = "0.1.0"

tasks {
    patchPluginXml {
        sinceBuild.set("232")
        untilBuild.set("242.*")
    }
    buildSearchableOptions { enabled = false }
}
