# Chaquopy runtime is invoked through the public Python API and reflection-like
# attr lookup; keep the runtime entry points and app classes intact.
-keep class com.chaquo.python.** { *; }
-keep class com.beetsandroid.** { *; }
