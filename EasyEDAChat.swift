import AppKit
import SwiftUI

struct ChatLine: Identifiable {
    let id = UUID()
    let mine: Bool
    let text: String
}

@MainActor
final class Model: ObservableObject {
    @Published var lines: [ChatLine] = [
        ChatLine(
            mine: false,
            text: "Type an LCSC code and press Place. Choose a project folder and close KiCad before placing the part."
        )
    ]
    @Published var draft: String = ""
    @Published var busy = false
    @Published var projectPath = ""

    func chooseProject() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        if panel.runModal() == .OK, let url = panel.url { projectPath = url.path }
    }

    func send() {
        let message = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !message.isEmpty, !busy else { return }
        draft = ""
        say(true, message)
        let ids = Self.lcscIDs(in: message)
        guard ids.count <= 20, ids.allSatisfy({ $0.count <= 15 }) else {
            say(false, "Enter up to 20 LCSC codes, each with at most 14 digits.")
            return
        }
        guard !ids.isEmpty else {
            say(false, "Send an LCSC code such as C20467913.")
            return
        }
        guard !projectPath.isEmpty else { say(false, "Choose your KiCad project folder first."); return }
        busy = true
        let project = projectPath
        Task.detached {
            let result = Model.place(ids: ids, project: project)
            await MainActor.run {
                self.busy = false
                self.say(false, result)
            }
        }
    }

    private static func lcscIDs(in message: String) -> [String] {
        guard let regex = try? NSRegularExpression(pattern: "C[0-9]+", options: .caseInsensitive) else { return [] }
        let range = NSRange(message.startIndex..<message.endIndex, in: message)
        return regex.matches(in: message, range: range).compactMap { match in
            Range(match.range, in: message).map { String(message[$0]).uppercased() }
        }
    }

    private func say(_ mine: Bool, _ text: String) {
        lines.append(ChatLine(mine: mine, text: text))
    }

    nonisolated static func place(ids: [String], project: String) -> String {
        var notes: [String] = []
        for id in ids {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            guard let script = Bundle.main.url(forResource: "place_part", withExtension: "py") else {
                return "The placement helper is missing. Rebuild EasyEDA Chat."
            }
            process.arguments = ["-E", "-s", "-B", script.path, id]
            let keys = ["HOME", "TMPDIR", "LANG", "LC_ALL", "EASYEDA_PYTHON",
                        "EASYEDA_LIBRARY", "KICAD_CLI", "KICAD_PYTHON"]
            var environment = ProcessInfo.processInfo.environment.filter { keys.contains($0.key) }
            environment["PATH"] = "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin"
            environment["EASYEDA_PROJECT"] = project
            process.environment = environment
            let out = Pipe()
            process.standardOutput = out
            process.standardError = out
            do {
                try process.run()
            } catch {
                notes.append(error.localizedDescription)
                continue
            }
            let log = String(data: out.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            process.waitUntilExit()
            let combined = log.trimmingCharacters(in: .whitespacesAndNewlines)
            if process.terminationStatus != 0 {
                notes.append(combined.isEmpty ? "\(id) failed" : combined)
            } else {
                notes.append(combined.isEmpty ? "\(id) placed" : combined)
            }
        }
        return notes.joined(separator: "\n")
    }
}

struct ContentView: View {
    @StateObject private var model = Model()

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Place LCSC part")
                    .font(.headline)
                Spacer()
                Button("Choose project folder") { model.chooseProject() }
                Text(model.projectPath.isEmpty ? "No project selected" : model.projectPath)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)

            Divider()

            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 8) {
                        ForEach(model.lines) { line in
                            HStack {
                                if line.mine { Spacer(minLength: 48) }
                                Text(line.text)
                                    .textSelection(.enabled)
                                    .padding(10)
                                    .background(line.mine ? Color.accentColor.opacity(0.22) : Color(nsColor: .controlBackgroundColor))
                                    .clipShape(RoundedRectangle(cornerRadius: 10))
                                if !line.mine { Spacer(minLength: 48) }
                            }
                            .id(line.id)
                        }
                    }
                    .padding(16)
                }
                .onChange(of: model.lines.count) { _, _ in
                    if let last = model.lines.last {
                        proxy.scrollTo(last.id, anchor: .bottom)
                    }
                }
            }

            Divider()

            HStack(spacing: 8) {
                TextField("LCSC code, like C20467913", text: $model.draft)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { model.send() }
                Button(model.busy ? "Working…" : "Place") { model.send() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(model.busy || model.draft.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .padding(12)
        }
        .frame(minWidth: 640, minHeight: 420)
    }
}

@main
struct EasyEDAChatApp: App {
    init() {
        #if IMPORT_TEST
        if let folder = ProcessInfo.processInfo.environment["EASYEDA_PROJECT"] {
            print(Model.place(ids: Array(CommandLine.arguments.dropFirst()), project: folder))
            exit(0)
        }
        #endif
    }

    var body: some Scene {
        WindowGroup {
            ContentView()
        }
        .defaultSize(width: 760, height: 520)
    }
}
