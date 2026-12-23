import java.security.MessageDigest

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val repo: File = rootProject.projectDir.parentFile          // the repository: server/, engine/, assets/, app/dist/
val gameDir = layout.buildDirectory.dir("game-assets")

android {
    namespace = "com.ignaris.digital"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.ignaris.digital"
        minSdk = 24
        targetSdk = 35
        versionCode = (System.getenv("IGNARIS_VERSION_CODE") ?: "1").toInt()
        versionName = System.getenv("IGNARIS_VERSION_NAME") ?: "0.1.0"
        // 64-bit phones (Chaquopy 17 has no 32-bit Python), and emulators
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    // CI signs with the project's key (GitHub secret), so each new APK installs over the last; without it, the debug key.
    val keystore = System.getenv("IGNARIS_KEYSTORE")
    signingConfigs {
        // A fixed debug key kept in the repository (public password "android", as every Android debug key): every build is
        // signed alike, so a new APK installs over the last and keeps the player's decks. Not for the Play Store.
        getByName("debug") {
            storeFile = rootProject.file("debug.keystore")
            storePassword = "android"; keyAlias = "androiddebugkey"; keyPassword = "android"
        }
        create("release") {
            if (keystore != null) {
                storeFile = file(keystore)
                storePassword = System.getenv("IGNARIS_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("IGNARIS_KEY_ALIAS") ?: "ignaris"
                keyPassword = System.getenv("IGNARIS_KEY_PASSWORD") ?: System.getenv("IGNARIS_KEYSTORE_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (keystore != null) "release" else "debug")
        }
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    sourceSets["main"].assets.srcDir(gameDir)
    androidResources { noCompress += listOf("webp", "png", "json", "py", "js", "css", "html", "woff2", "txt") }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        pyc { src = false }
    }
}

// The game's own files, packed as assets under game/: the match server, the rules engine, the built screens and the art the
// screens use. MainActivity copies them to the phone's storage on first start (and after each update): files.txt lists them,
// its first line is a stamp of their contents.
val gameFiles = tasks.register<Sync>("gameFiles") {
    into(gameDir.map { it.dir("game") })
    exclude("**/.*")                       // Android leaves files named .something out of the APK (e.g. .gitkeep)
    from(File(repo, "server")) { into("server"); include("ignaris_server/*.py", "data/**"); exclude("**/__pycache__/**") }
    from(File(repo, "engine/playtester")) { into("engine/playtester"); include("*.py", "*.json"); exclude("tests.py", "sim.py") }
    from(File(repo, "app/dist")) { into("ui") }
    from(File(repo, "assets")) {
        into("assets")
        include("catalog.json", "catalog.js", "brand/**", "fonts/**", "icons/**", "cards/studio/**")
    }
    doFirst {
        check(File(repo, "app/dist/index.html").exists()) { "Build the screens first: cd app && npm ci && npx vite build" }
        check(File(repo, "engine/playtester/assets.py").exists()) { "Generate the engine's card list first: cd engine/playtester && python build_assets.py" }
    }
    doLast {
        val root = destinationDir
        val files = root.walkTopDown().filter { it.isFile && it.name != "files.txt" }.map { it.relativeTo(root).invariantSeparatorsPath }.sorted().toList()
        val md = MessageDigest.getInstance("SHA-256")
        files.forEach { md.update(it.toByteArray()); md.update(File(root, it).readBytes()) }
        val stamp = md.digest().joinToString("") { "%02x".format(it) }.take(16)
        File(root, "files.txt").writeText((listOf(stamp) + files).joinToString("\n"))
        println("Game files: ${files.size} files, stamp $stamp")
    }
}
tasks.named("preBuild") { dependsOn(gameFiles) }
