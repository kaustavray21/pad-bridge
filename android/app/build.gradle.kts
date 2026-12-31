import java.time.Duration

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "local.padbridge.client"
    compileSdk = 35
    buildToolsVersion = "35.0.0"

    defaultConfig {
        applicationId = "local.padbridge.client"
        // Android 12+: modern MediaCodec low-latency decoding and window insets APIs.
        // The OnePlus Pad Go runs Android 14 (API 34).
        minSdk = 31
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0-dev"
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
        }
        release {
            isMinifyEnabled = false
            // Release signing is configured in Phase 7; keys never live in this repository.
        }
        // The build people use: small, and without the debug build's slowdowns. It has the debug
        // build's id and signing key, so either one installs over the other and keeps the pairing.
        create("optimised") {
            initWith(getByName("release"))
            applicationIdSuffix = ".debug"
            signingConfig = signingConfigs.getByName("debug")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            matchingFallbacks += "release"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        buildConfig = true
        compose = true
    }

    testOptions {
        unitTests.all {
            // Lets unit tests read the shared protocol spec from the repository.
            it.systemProperty("padbridge.repoRoot", rootProject.projectDir.parentFile.absolutePath)
            // A hung test fails the build instead of blocking it.
            it.timeout.set(Duration.ofMinutes(2))
        }
    }
}

kotlin {
    // Build with the installed JDK (17+); emit JVM 17 bytecode.
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material3)
    implementation(libs.compose.icons)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.activity.compose)
    debugImplementation(libs.compose.ui.tooling)
    testImplementation(libs.junit)
    testImplementation(libs.orgjson)
}
