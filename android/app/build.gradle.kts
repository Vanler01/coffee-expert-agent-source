// Coffee Expert Agent — แอป Android แบบห่อเว็บ (WebView เปิดเว็บเวอร์ชันจริง) · ไม่มีไลบรารีเพิ่ม
plugins {
    id("com.android.application")
}

android {
    namespace = "io.github.vanler01.coffeeexpertagent"
    compileSdk { version = release(37) }

    defaultConfig {
        applicationId = "io.github.vanler01.coffeeexpertagent"
        minSdk = 24
        targetSdk = 37
        versionCode = 1100
        versionName = "11.0"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
}
