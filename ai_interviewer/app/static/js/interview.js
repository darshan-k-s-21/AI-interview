const interviewId = sessionStorage.getItem("interviewId");
const messages = document.querySelector("#messages");
const form = document.querySelector("#answer-form");
const answerInput = document.querySelector("#answer");
const loading = document.querySelector("#chat-loading");
document.querySelector("#role-title").textContent = sessionStorage.getItem("jobRole") || "Interview";

function addMessage(role, content) {
  const item = document.createElement("div");
  item.className = `message ${role}`;
  const name = role === "applicant"
    ? sessionStorage.getItem("applicantName") || "You"
    : "Priya";
  const avatar = document.createElement("span");
  avatar.className = "message-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = name.charAt(0).toUpperCase();

  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  const meta = document.createElement("div");
  meta.className = "message-meta";
  const speaker = document.createElement("strong");
  speaker.textContent = name;
  const label = document.createElement("span");
  label.textContent = role === "applicant" ? "YOU" : "AI INTERVIEWER";
  const text = document.createElement("p");
  text.className = "message-text";
  text.textContent = content;

  meta.append(speaker, label);
  bubble.append(meta, text);
  item.append(avatar, bubble);
  messages.appendChild(item);
  messages.scrollTop = messages.scrollHeight;
}

function setThinking(thinking) {
  if (thinking) {
    messages.appendChild(loading);
    loading.classList.remove("d-none");
    messages.scrollTop = messages.scrollHeight;
  } else {
    loading.classList.add("d-none");
  }
}

function updateProgress(index, total) {
  document.querySelector("#interview-progress").style.width = `${Math.min(100, (index / total) * 100)}%`;
  document.querySelector("#question-counter").textContent = `Question ${Math.min(index + 1, total)} of ${total}`;
}

async function start() {
  try {
    setThinking(true);
    const result = await apiRequest(`/api/v1/interviews/${interviewId}/start`, {method: "POST"});
    addMessage("interviewer", result.message.content);
    updateProgress(0, result.interview.question_count);
  } catch (error) {
    addMessage("interviewer", `Unable to start: ${error.message}`);
  } finally {
    setThinking(false);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const answer = answerInput.value.trim();
  if (!answer) return;
  addMessage("applicant", answer);
  answerInput.value = "";
  answerInput.disabled = true;
  form.querySelector("button").disabled = true;
  setThinking(true);
  try {
    const result = await apiRequest(`/api/v1/interviews/${interviewId}/answer`, {
      method: "POST",
      body: JSON.stringify({answer})
    });
    if (result.completed) {
      await apiRequest(`/api/v1/interviews/${interviewId}/complete`, {method: "POST"});
      window.location.href = "/result";
      return;
    }
    addMessage("interviewer", result.message.content);
    updateProgress(result.interview.current_question_index, result.interview.question_count);
  } catch (error) {
    addMessage("interviewer", `Unable to continue: ${error.message}`);
  } finally {
    setThinking(false);
    answerInput.disabled = false;
    form.querySelector("button").disabled = false;
    answerInput.focus();
  }
});

answerInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

document.querySelector("#delete-button").addEventListener("click", async () => {
  if (!confirm("Delete this interview and its resume permanently?")) return;
  await apiRequest(`/api/v1/interviews/${interviewId}`, {method:"DELETE"});
  sessionStorage.clear();
  window.location.href = "/";
});

start();
