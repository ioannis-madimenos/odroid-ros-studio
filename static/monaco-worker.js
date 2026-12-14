// Same-origin bootstrap for Monaco's web worker (avoids data: URL workers).
self.MonacoEnvironment = { baseUrl: self.location.origin + "/static/vendor/monaco/" };
importScripts(self.location.origin + "/static/vendor/monaco/vs/base/worker/workerMain.js");
