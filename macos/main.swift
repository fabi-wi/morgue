// Morgue for macOS: a window around Morgue.html.
// The library (originals, keyframes, index) lives in a normal folder, by default ~/Movies/Morgue.
// Build with macos/build.sh. No Xcode project needed, only the command line tools.

import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    var timer: Timer?
    var lastIndexStamp: Date?
    let selftestOut = ProcessInfo.processInfo.environment["MORGUE_SELFTEST"]
    let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "dev"

    // MARK: library folder

    var root: URL {
        if let p = UserDefaults.standard.string(forKey: "libraryRoot") {
            return URL(fileURLWithPath: p, isDirectory: true)
        }
        return FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Movies/Morgue", isDirectory: true)
    }

    /// Makes sure the folder exists and carries the current tool, guide and browser version of the app.
    func prepareLibrary() {
        let fm = FileManager.default
        for sub in ["library", "inbox", "tools"] {
            try? fm.createDirectory(at: root.appendingPathComponent(sub), withIntermediateDirectories: true)
        }
        let copies: [(String, String, String)] = [
            ("morgue", "py", "tools/morgue.py"),
            ("HOW-TO-ADD", "md", "tools/HOW-TO-ADD.md"),
            ("Morgue", "html", "Morgue.html"),
        ]
        for (name, ext, dest) in copies {
            guard let src = Bundle.main.url(forResource: name, withExtension: ext),
                  let data = try? Data(contentsOf: src) else { continue }
            let dst = root.appendingPathComponent(dest)
            if (try? Data(contentsOf: dst)) != data {
                try? data.write(to: dst, options: .atomic)
            }
        }
    }

    func indexStamp() -> Date? {
        let p = root.appendingPathComponent("library/index.js").path
        return (try? FileManager.default.attributesOfItem(atPath: p))?[.modificationDate] as? Date
    }

    // MARK: launch

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        prepareLibrary()

        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "morgue")
        cfg.mediaTypesRequiringUserActionForPlayback = []
        cfg.preferences.isElementFullscreenEnabled = true

        let frame = NSRect(x: 0, y: 0, width: 1440, height: 900)
        web = WKWebView(frame: frame, configuration: cfg)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.autoresizingMask = [.width, .height]

        window = NSWindow(contentRect: frame,
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Morgue"
        window.minSize = NSSize(width: 760, height: 520)
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("MorgueMain")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        load()
        // a reference filed from outside (Claude, the command line) shows up without a manual reload
        timer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            let stamp = self.indexStamp()
            if stamp != self.lastIndexStamp {
                self.lastIndexStamp = stamp
                self.web.reload()
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func jsString(_ s: String) -> String {
        guard let d = try? JSONSerialization.data(withJSONObject: [s]),
              let t = String(data: d, encoding: .utf8) else { return "\"\"" }
        return String(t.dropFirst().dropLast())
    }

    func load() {
        let ucc = web.configuration.userContentController
        ucc.removeAllUserScripts()
        var rootURL = root.absoluteString
        if !rootURL.hasSuffix("/") { rootURL += "/" }
        let js = "window.MORGUE_ROOT = \(jsString(rootURL)); window.MORGUE_APP = \(jsString(version));"
        ucc.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        guard let html = Bundle.main.url(forResource: "Morgue", withExtension: "html") else {
            fatalError("Morgue.html is missing from the app bundle")
        }
        lastIndexStamp = indexStamp()
        // originals can sit anywhere (another folder, an external drive), so the page may read all files
        web.loadFileURL(html, allowingReadAccessTo: URL(fileURLWithPath: "/"))
    }

    // MARK: menu

    func buildMenu() {
        let main = NSMenu()

        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Morgue", action: #selector(about), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Morgue", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Morgue", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let fileItem = NSMenuItem(); main.addItem(fileItem)
        let fileMenu = NSMenu(title: "File")
        fileMenu.addItem(withTitle: "Choose Library Folder…", action: #selector(chooseLibrary), keyEquivalent: "o")
        let showLib = fileMenu.addItem(withTitle: "Show Library in Finder", action: #selector(showLibrary), keyEquivalent: "l")
        showLib.keyEquivalentModifierMask = [.command, .shift]
        let showInbox = fileMenu.addItem(withTitle: "Open Inbox", action: #selector(openInbox), keyEquivalent: "i")
        showInbox.keyEquivalentModifierMask = [.command, .shift]
        fileItem.submenu = fileMenu

        let editItem = NSMenuItem(); main.addItem(editItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        let redo = editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        let viewItem = NSMenuItem(); main.addItem(viewItem)
        let viewMenu = NSMenu(title: "View")
        viewMenu.addItem(withTitle: "Reload", action: #selector(reload), keyEquivalent: "r")
        let full = viewMenu.addItem(withTitle: "Enter Full Screen", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        full.keyEquivalentModifierMask = [.command, .control]
        viewItem.submenu = viewMenu

        let windowItem = NSMenuItem(); main.addItem(windowItem)
        let windowMenu = NSMenu(title: "Window")
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Zoom", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        windowItem.submenu = windowMenu
        NSApp.windowsMenu = windowMenu

        NSApp.mainMenu = main
    }

    @objc func about() {
        let credits = NSAttributedString(
            string: "A local reference board for videos and photos.\nAfter an idea and the photo timeline app by Simon Rosbach.\ngithub.com/fabi-wi/morgue",
            attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.labelColor])
        NSApp.orderFrontStandardAboutPanel(options: [.credits: credits])
    }

    @objc func reload() { web.reload() }

    @objc func showLibrary() { NSWorkspace.shared.open(root) }

    @objc func openInbox() { NSWorkspace.shared.open(root.appendingPathComponent("inbox")) }

    @objc func chooseLibrary() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.directoryURL = root
        panel.message = "Choose the folder that holds your Morgue library. An empty folder starts a new one."
        panel.prompt = "Use This Folder"
        if panel.runModal() == .OK, let url = panel.url {
            UserDefaults.standard.set(url.path, forKey: "libraryRoot")
            prepareLibrary()
            load()
        }
    }

    // MARK: messages from the page

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any] else { return }
        if let text = body["copy"] as? String {
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(text, forType: .string)
        }
        if let path = body["reveal"] as? String {
            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
        }
    }

    // MARK: links leave the app

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, let scheme = url.scheme?.lowercased(),
           scheme == "http" || scheme == "https" || scheme == "mailto" {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url { NSWorkspace.shared.open(url) }
        return nil
    }

    // MARK: self-test (MORGUE_SELFTEST=/path/to/screenshot.png)

    var selftestStarted = false

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard let out = selftestOut, !selftestStarted else { return }
        selftestStarted = true
        timer?.invalidate()
        let first = """
        JSON.stringify({root: window.MORGUE_ROOT, items: (window.MORGUE || {items: []}).items.length,
          tiles: document.querySelectorAll('#wall .tile').length,
          brokenPosters: [...document.querySelectorAll('#wall img')].filter(i => i.complete && !i.naturalWidth).length,
          native: !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.morgue),
          storage: (() => { try { localStorage.setItem('morgueTest', '1'); return localStorage.getItem('morgueTest'); } catch (e) { return String(e); } })()})
        """
        let open = """
        (() => { const it = (window.MORGUE || {items: []}).items.find(i => i.kind === 'video' && i.media.location === 'local');
          if (!it) return 'no local video';
          openDetail(it.id);
          setTimeout(() => { const v = document.querySelector('#stage video'); if (v) { v.muted = true; v.play(); } }, 800);
          return it.id; })()
        """
        let second = """
        (() => { const v = document.querySelector('#stage video');
          return JSON.stringify({video: !!v, readyState: v ? v.readyState : -1, duration: v ? v.duration : 0,
            currentTime: v ? v.currentTime : 0, error: v && v.error ? v.error.code : null,
            note: (document.querySelector('#stage .off') || {}).textContent || '',
            frames: document.querySelectorAll('#frames button').length,
            brokenFrames: [...document.querySelectorAll('#frames img')].filter(i => i.complete && !i.naturalWidth).length}); })()
        """
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
            webView.evaluateJavaScript(first) { r, e in
                print("SELFTEST wall:", r ?? "nil", e.map { String(describing: $0) } ?? "")
                webView.evaluateJavaScript(open) { r, e in
                    print("SELFTEST open:", r ?? "nil", e.map { String(describing: $0) } ?? "")
                    DispatchQueue.main.asyncAfter(deadline: .now() + 5.0) {
                        webView.evaluateJavaScript(second) { r, e in
                            print("SELFTEST video:", r ?? "nil", e.map { String(describing: $0) } ?? "")
                            webView.takeSnapshot(with: nil) { image, _ in
                                if let tiff = image?.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                                   let png = rep.representation(using: .png, properties: [:]) {
                                    try? png.write(to: URL(fileURLWithPath: out))
                                    print("SELFTEST screenshot:", out)
                                }
                                fflush(stdout)
                                NSApp.terminate(nil)
                            }
                        }
                    }
                }
            }
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
