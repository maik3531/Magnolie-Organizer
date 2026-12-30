import java.security.MessageDigest
import java.util.zip.ZipFile

plugins {
    id("com.android.application")
}

// Refs #810: the production owner supplies reviewed, source-bound release
// metadata. Ordinary/debug invocations retain their existing identity and gate.
val productionRelease = providers.gradleProperty("tabletProductionRelease").orNull == "true"
val productionVersionCode = if (productionRelease) {
    val value = providers.gradleProperty("tabletReleaseVersionCode").orNull?.toIntOrNull()
    require(value != null && value in 1..2100000000) { "A positive approved tablet release versionCode is required" }
    value
} else 20030
val productionVersionName = if (productionRelease) {
    val value = providers.gradleProperty("tabletReleaseVersionName").orNull
    require(value != null && Regex("[0-9]+\\.[0-9]+\\.[0-9]+").matches(value)) {
        "An approved stable tablet release versionName is required"
    }
    value
} else "2.0.30Beta"

val projection = tasks.register<Exec>("projectDesktop") {
    workingDir(rootDir)
    commandLine(System.getenv("MAGNOLIE_JS_RUNTIME") ?: "bun", "tools/project-web.cjs")
    environment("MAGNOLIE_TABLET_WEB_RELEASE_VERSION", if (productionRelease) productionVersionName else "")
    // Always reread the live canonical source, including concurrent UI corrections.
    outputs.upToDateWhen { false }
}
// Verify the resolved dependency, not merely the version string in this script.
// This intentionally targets the new TZDB backport only; it does not weaken any
// repository-wide dependency verification or accept replacement providers.
val verifyThreeTenRuntime = tasks.register("verifyThreeTenRuntime") {
    doLast {
        val runtime = if (productionRelease) "releaseRuntimeClasspath" else "debugRuntimeClasspath"
        val candidates = configurations.getByName(runtime).resolvedConfiguration.resolvedArtifacts
            .filter { it.moduleVersion.id.group == "org.threeten" && it.moduleVersion.id.name == "threetenbp" }
        check(candidates.size == 1) { "Exactly one verified ThreeTenBP runtime artifact is required" }
        val artifact = candidates.single()
        check(artifact.moduleVersion.id.version == "1.7.5" && artifact.file.extension == "jar") {
            "Unexpected ThreeTenBP version or runtime artifact type"
        }
        fun sha256(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes)
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        check(sha256(artifact.file.readBytes()) == "58c5593452f871ebf736dfda3bf8f3bc0de4e92cec61bc19c8ad81f9dfb70d72") {
            "Resolved ThreeTenBP runtime JAR does not match the verified published artifact"
        }
        ZipFile(artifact.file).use { archive ->
            val entry = archive.getEntry("org/threeten/bp/TZDB.dat") ?: error("ThreeTenBP runtime has no complete TZDB resource")
            check(sha256(archive.getInputStream(entry).use { it.readBytes() }) == "e28750a597bca9fe12fc927d6e8dd71cc71e9195a90e2bc7490265ffa10f1b12") {
                "ThreeTenBP TZDB resource does not match the verified full database"
            }
        }
    }
}

// One authoritative shared resource, verified before packaging and compilation.
val normativeTimezoneResources = layout.buildDirectory.dir("generated/normative-timezones/resources")
val prepareNormativeTimezones = tasks.register("prepareNormativeTimezones") {
    val payload = rootProject.file("../port-adapters/timezones/tzdb-2026egtz.json")
    val license = rootProject.file("../port-adapters/timezones/LICENSE-tzdb.txt")
    inputs.files(payload,license)
    outputs.dir(normativeTimezoneResources)
    outputs.upToDateWhen { false }
    doLast {
        val bytes=payload.readBytes()
        val hash=MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
        check(hash=="2e6b1c9da8c9b2a98d8b9c9c6addb4b93b6de37a19e76120361eff245cc87e9c") {
            "Normative timezone resource does not match the approved shared payload"
        }
        val destination=normativeTimezoneResources.get().dir("normative-timezones").asFile
        check(!destination.exists() || destination.deleteRecursively()) { "Cannot clear generated timezone resources" }
        check(destination.mkdirs()) { "Cannot prepare generated timezone resources" }
        File(destination,"tzdb-2026egtz.json").writeBytes(bytes)
        license.copyTo(File(destination,"LICENSE-tzdb.txt"),overwrite=true)
    }
}

val betaDebugKey = rootProject.file(".debug-signing/beta-debug.keystore")
val createBetaDebugKey = tasks.register<Exec>("createBetaDebugKey") {
    onlyIf { !betaDebugKey.exists() }
    doFirst { betaDebugKey.parentFile.mkdirs() }
    commandLine(File(System.getProperty("java.home"), "bin/keytool"), "-genkeypair",
        "-keystore", betaDebugKey, "-storepass", "android", "-keypass", "android",
        "-alias", "androiddebugkey", "-dname", "CN=Android Debug,O=Magnolie Tablet Beta,C=DE",
        "-keyalg", "RSA", "-keysize", "2048", "-validity", "3650")
}

// AGP built-in Kotlin has no per-source-directory include filter. Copy only
// the two existing storage helpers, never the Notes application or transports.
val sharedStorageSources = layout.buildDirectory.dir("generated/shared-storage/kotlin")
val prepareSharedStorageSources = tasks.register<Sync>("prepareSharedStorageSources") {
    from(rootProject.file("../magnolie-notes/app/src/main/java")) {
        include("io/gitlab/maik3531/magnolienotes/daten/DatenDateiKrypto.kt",
            "io/gitlab/maik3531/magnolienotes/daten/DateiDauerhaft.kt")
    }
    into(sharedStorageSources)
}

android {
    namespace = "io.gitlab.maik3531.magnolietabletbeta"
    // Compiler preparation does not raise the product's behavior target.
    compileSdk { version = release(37) { minorApiLevel = 2 } }
    buildToolsVersion = "36.0.0"
    val contributorHash = providers.environmentVariable("MAGNOLIE_CONTRIBUTOR_HASH").orNull.orEmpty().trim()
    require(contributorHash.isEmpty() || contributorHash.matches(Regex("[0-9a-fA-F]{64}"))) {
        "Invalid Contributor branding digest"
    }
    buildFeatures { buildConfig = true }
    defaultConfig {
        applicationId = if (productionRelease) "io.gitlab.maik3531.magnolieorganizer.tablet"
            else "io.gitlab.maik3531.magnolieorganizer.tablet.beta"
        minSdk = 26
        targetSdk = 35
        versionCode = productionVersionCode
        versionName = productionVersionName
        manifestPlaceholders["tabletReleaseVersionName"] = productionVersionName
        buildConfigField("String", "CONTRIBUTOR_HASH", "\"$contributorHash\"")
        // AGP writes one runner to the merged test manifest. Only the isolated
        // #791 debug probe needs the synthetic provider Application.
        testInstrumentationRunner = if (!productionRelease &&
            providers.gradleProperty("tabletImportCancellationTest").orNull == "true")
            "io.gitlab.maik3531.magnolietabletbeta.ImportCancellationInstrumentation"
        else "io.gitlab.maik3531.magnolietabletbeta.NativeTabletInstrumentation"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    signingConfigs.getByName("debug").storeFile = betaDebugKey
    buildTypes.getByName("release") {
        // The separate owner signs the verified unsigned APK with an external
        // tablet-only key. Gradle never selects or generates a production key.
        signingConfig = null
        isDebuggable = false
        isMinifyEnabled = false
    }
    sourceSets["androidTest"].assets.directories.add(rootProject.file("../port-adapters/tests").absolutePath)
    sourceSets["androidTest"].kotlin.directories.add(rootProject.file("tests/input").absolutePath)
    sourceSets["test"].kotlin.directories.add(rootProject.file("tests/input").absolutePath)
    sourceSets["main"].kotlin.directories.add(sharedStorageSources.get().asFile.absolutePath)
    sourceSets["main"].assets.directories.add(layout.buildDirectory.dir("generated/projection/assets").get().asFile.absolutePath)
    sourceSets["main"].res.directories.add(layout.buildDirectory.dir("generated/projection/res").get().asFile.absolutePath)
    sourceSets["main"].resources.directories.add(normativeTimezoneResources.get().asFile.absolutePath)
    testOptions { unitTests.isReturnDefaultValues = false }
}
androidComponents {
    beforeVariants(selector().withBuildType("debug")) { variant ->
        // A production invocation must never produce a debug APK with the
        // production applicationId, even through an umbrella Gradle task.
        if (productionRelease) variant.enable = false
    }
}
kotlin {
    jvmToolchain(21)
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}
tasks.named("preBuild") { dependsOn(projection, verifyThreeTenRuntime, prepareNormativeTimezones, prepareSharedStorageSources) }
tasks.matching { it.name == "validateSigningDebug" }.configureEach { dependsOn(createBetaDebugKey) }
tasks.configureEach {
    if (name.startsWith("compile") || name.startsWith("test") || name.endsWith("JavaRes")) dependsOn(verifyThreeTenRuntime,prepareNormativeTimezones,prepareSharedStorageSources)
    if (name.contains("Release")) doFirst {
        check(productionRelease) { "Development gate supports debug only; production workflow required." }
    }
    if (productionRelease && (name.contains("Debug") || name.contains("AndroidTest"))) doFirst {
        error("Production gate cannot build, sign or instrument a debug/test APK")
    }
}
tasks.withType<Test>().configureEach {
    systemProperty("tablet.root", rootDir.absolutePath)
    inputs.file(rootProject.file("artifacts/a3-editor-vectors.json"))
    maxHeapSize = "512m"
    maxParallelForks = 1
    jvmArgs("-XX:ActiveProcessorCount=2")
    testLogging { events("passed", "failed", "skipped") }
}
dependencies {
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    testImplementation("com.squareup.okhttp3:okhttp-tls:4.12.0")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.core:core:1.13.1")
    implementation("org.threeten:threetenbp:1.7.5")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
