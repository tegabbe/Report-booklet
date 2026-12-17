[app]
title = Report Booklet
package.name = reportbooklet
package.domain = org.tegabbe
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,html,css,js,json,sqlite3
source.exclude_dirs = tests,bin,.buildozer,.github,.vscode,__pycache__
source.exclude_patterns = *.pyc,*.pyo,__pycache__/*,backups/*,apex_export.json,csv_export/*
version = 1.0
requirements = python3,flask,sqlite3
orientation = portrait
fullscreen = 1
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.ndk = 25b
android.ndk_api = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.build_tools_version = 33.0.2
android.skip_update = True
p4a.bootstrap = webview

[buildozer]
log_level = 2
warn_on_root = 0
