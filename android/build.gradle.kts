// Ignaris Digital for Android: the same match server and screens as the PC app. Chaquopy runs the Python match server
// (and the Card Studio rules engine) on the phone; a full-screen WebView shows the screens. Build: see README.md.
plugins {
    id("com.android.application") version "8.7.3" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}
