from whitenoise.storage import CompressedManifestStaticFilesStorage


class StaticStorage(CompressedManifestStaticFilesStorage):
    """WhiteNoise's hashed, compressed storage, also rewriting the planner's ES module
    imports ("./time.js" -> "./time.3f2a….js"), so a deploy never pairs a new main.js
    with an old, browser-cached time.js."""

    support_js_module_import_aggregation = True
