import java.security.MessageDigest

plugins { kotlin("jvm") version "2.4.21" }
repositories { mavenCentral() }
java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}
kotlin {
    jvmToolchain(21)
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}
dependencies {
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.threeten:threetenbp:1.7.5")
    implementation("org.json:json:20240303")
    testImplementation("junit:junit:4.13.2")
}
val verifyThreeTenRuntime = tasks.register("verifyThreeTenRuntime") {
    doLast {
        val jars = configurations.getByName("testRuntimeClasspath").resolvedConfiguration.resolvedArtifacts
            .filter { it.moduleVersion.id.group == "org.threeten" && it.moduleVersion.id.name == "threetenbp" }
        check(jars.size == 1 && jars.single().moduleVersion.id.version == "1.7.5")
        val hash = MessageDigest.getInstance("SHA-256").digest(jars.single().file.readBytes())
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        check(hash == "58c5593452f871ebf736dfda3bf8f3bc0de4e92cec61bc19c8ad81f9dfb70d72")
    }
}
tasks.withType<Test>().configureEach {
    dependsOn(verifyThreeTenRuntime)
    useJUnit()
    maxHeapSize = "512m"
    maxParallelForks = 1
    jvmArgs("-XX:ActiveProcessorCount=2")
    testLogging { events("passed", "failed", "skipped") }
}
