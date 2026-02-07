const statusEl = document.getElementById("status");
const chatEl = document.getElementById("chat");
const logsEl = document.getElementById("logs");
const toolsEl = document.getElementById("tools");
const inputEl = document.getElementById("input");
const sendBtn = document.getElementById("send");
const connectBtn = document.getElementById("connect");
const disconnectBtn = document.getElementById("disconnect");
const serverPathEl = document.getElementById("serverPath");
const offlineEl = document.getElementById("offline");
const modelEl = document.getElementById("model");
const clearBtn = document.getElementById("clearChat");
const autoPrBtn = document.getElementById("autoPr");
const repoPathEl = document.getElementById("repoPath");
const branchNameEl = document.getElementById("branchName");
const commitMessageEl = document.getElementById("commitMessage");
const prTitleEl = document.getElementById("prTitle");
const prBodyEl = document.getElementById("prBody");
const checkCommandsEl = document.getElementById("checkCommands");
const fixInstructionsEl = document.getElementById("fixInstructions");

let ws = null;

const addLog = (text) => {
  const div = document.createElement("div");
  div.className = "log-item";
  div.textContent = text;
  logsEl.prepend(div);
};

const addBubble = (role, text) => {
  const div = document.createElement("div");
  div.className = `bubble ${role}`;
  div.textContent = text;
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
};

const setStatus = (text, ok = false) => {
  statusEl.textContent = text;
  statusEl.style.borderColor = ok ? "#3ed598" : "#26313c";
};

const renderTools = (tools) => {
  toolsEl.innerHTML = "";
  tools.forEach((tool) => {
    const card = document.createElement("div");
    card.className = "tool-card";
    const title = document.createElement("h4");
    title.textContent = tool.name;
    const desc = document.createElement("div");
    desc.textContent = tool.description || "";
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(tool.input_schema, null, 2);
    card.appendChild(title);
    card.appendChild(desc);
    card.appendChild(pre);
    toolsEl.appendChild(card);
  });
};

const connect = () => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    addLog("Already connected.");
    return;
  }
  ws = new WebSocket(`ws://${window.location.host}/ws`);

  ws.onopen = () => {
    const payload = {
      type: "connect",
      server_path: serverPathEl.value.trim(),
      offline: offlineEl.checked,
      model: modelEl.value.trim(),
    };
    ws.send(JSON.stringify(payload));
    addLog("Connecting...");
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "status") {
      setStatus(msg.message, msg.message === "Connected.");
      addLog(msg.message);
    } else if (msg.type === "tools") {
      renderTools(msg.tools || []);
      addLog("Tools loaded.");
    } else if (msg.type === "response") {
      addBubble("assistant", msg.text);
    } else if (msg.type === "error") {
      addLog(`Error: ${msg.message}`);
    } else if (msg.type === "pr") {
      addLog(`PR created: ${msg.data.url || "unknown"}`);
      addBubble("assistant", `PR created: ${msg.data.url || "unknown"}`);
    }
  };

  ws.onclose = () => {
    setStatus("Disconnected");
    addLog("Disconnected.");
  };
};

const sendQuery = () => {
  const text = inputEl.value.trim();
  if (!text || !ws || ws.readyState !== WebSocket.OPEN) {
    return;
  }
  addBubble("user", text);
  ws.send(JSON.stringify({ type: "query", text }));
  inputEl.value = "";
};

connectBtn.addEventListener("click", connect);
disconnectBtn.addEventListener("click", () => {
  if (!ws || ws.readyState !== WebSocket.OPEN) {
    return;
  }
  ws.send(JSON.stringify({ type: "disconnect" }));
  ws.close();
});
sendBtn.addEventListener("click", sendQuery);
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendQuery();
  }
});
clearBtn.addEventListener("click", () => {
  chatEl.innerHTML = "";
});

autoPrBtn.addEventListener("click", () => {
  if (!ws || ws.readyState !== WebSocket.OPEN) {
    addLog("Not connected.");
    return;
  }
  const commands = checkCommandsEl.value
    .split("\n")
    .map((c) => c.trim())
    .filter(Boolean);
  ws.send(
    JSON.stringify({
      type: "auto_pr",
      repo_path: repoPathEl.value.trim(),
      branch_name: branchNameEl.value.trim(),
      commit_message: commitMessageEl.value.trim(),
      pr_title: prTitleEl.value.trim(),
      pr_body: prBodyEl.value.trim(),
      base: "main",
      check_commands: commands,
      fix_instructions: fixInstructionsEl.value.trim(),
    })
  );
  addLog("Auto PR started.");
});
