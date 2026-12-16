import { Room, RoomEvent, Track } from "https://cdn.jsdelivr.net/npm/livekit-client@2/+esm";

const interviewId = sessionStorage.getItem("interviewId");
const statusElement = document.querySelector("#video-status");
const setupPanel = document.querySelector("#video-setup");
const callPanel = document.querySelector("#video-call");
const managedCall = document.querySelector("#managed-video-call");
const hostedStartButton = document.querySelector("#hosted-start-button");
const hostedFinishButton = document.querySelector("#hosted-finish-button");
const hostedDeleteButton = document.querySelector("#hosted-delete-button");
const managedFrame = document.querySelector("#managed-video-frame");
const connectButton = document.querySelector("#connect-button");
const disconnectButton = document.querySelector("#disconnect-button");
const finishButton = document.querySelector("#finish-button");
const deleteButton = document.querySelector("#delete-button");
const videoContainer = document.querySelector("#avatar-video");
const audioContainer = document.querySelector("#livekit-audio");
const profileConsent = document.querySelector("#profile-consent");
let room;
let conversationId =
  interviewId && sessionStorage.getItem("videoConversationInterviewId") === interviewId
    ? sessionStorage.getItem("videoConversationId")
    : null;
let roomCredentials;
let connected = false;
let contextSent = false;
let hostedSessionStarted = false;

function showStatus(message, kind = "info") {
  statusElement.textContent = message;
  statusElement.className = `alert alert-${kind} mt-4`;
}

function attachTrack(track) {
  const element = track.attach();
  if (track.kind === Track.Kind.Video) {
    videoContainer.replaceChildren(element);
    element.autoplay = true;
    element.playsInline = true;
    element.classList.add("avatar-stream");
  } else if (track.kind === Track.Kind.Audio) {
    element.autoplay = true;
    audioContainer.appendChild(element);
  }
}

function updateConnectionButtons() {
  connectButton.disabled = connected;
  disconnectButton.disabled = !connected;
  finishButton.disabled = !conversationId;
}

async function connect() {
  if (!profileConsent.checked) {
    showStatus("Consent is required before sharing your profile with Beyond Presence.", "warning");
    return;
  }
  connectButton.disabled = true;
  showStatus("Creating your private video session…");
  try {
    if (!roomCredentials) {
      roomCredentials = await apiRequest(`/api/v1/interviews/${interviewId}/video-session`, {
        method: "POST",
        body: JSON.stringify({profile_consent: true})
      });
      conversationId = roomCredentials.conversation_id;
      sessionStorage.setItem("videoConversationId", conversationId);
      sessionStorage.setItem("videoConversationInterviewId", interviewId);
      updateConnectionButtons();
    }
    if (room) await room.disconnect();
    room = new Room({adaptiveStream: true, dynacast: true});
    room.on(RoomEvent.TrackSubscribed, attachTrack);
    room.on(RoomEvent.TrackUnsubscribed, (track) => track.detach().forEach((element) => element.remove()));
    room.on(RoomEvent.Disconnected, () => {
      connected = false;
      updateConnectionButtons();
      showStatus("Video session disconnected. You can reconnect or finish if you have answered.", "warning");
    });
    await room.connect(roomCredentials.livekit_url, roomCredentials.livekit_token);
    await room.startAudio();
    showStatus("Waiting for the interviewer avatar to join…");
    await waitForAgent(room);
    if (!contextSent) {
      showStatus("Sharing your role and resume profile with the interviewer…");
      await apiRequest(`/api/v1/interviews/${interviewId}/video-context`, {
        method: "POST",
        body: JSON.stringify({conversation_id: conversationId})
      });
      contextSent = true;
    }
    await room.localParticipant.setMicrophoneEnabled(true);
    connected = true;
    updateConnectionButtons();
    showStatus("Connected. Your personalized question is starting; answer aloud when ready.", "success");
  } catch (error) {
    connected = false;
    if (room) await room.disconnect();
    updateConnectionButtons();
    connectButton.disabled = false;
    showStatus(error.message, "danger");
  }
}

function waitForAgent(activeRoom) {
  if (activeRoom.remoteParticipants.size > 0) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      activeRoom.off(RoomEvent.ParticipantConnected, handleConnected);
      reject(new Error("The interviewer avatar did not join. Please try connecting again."));
    }, 30000);
    function handleConnected() {
      clearTimeout(timeout);
      activeRoom.off(RoomEvent.ParticipantConnected, handleConnected);
      resolve();
    }
    activeRoom.on(RoomEvent.ParticipantConnected, handleConnected);
  });
}

async function disconnect() {
  if (room && connected) await room.disconnect();
}

async function finish() {
  finishButton.disabled = true;
  showStatus("Saving the conversation transcript and generating your report…");
  try {
    if (room && connected) await room.disconnect();
    const id = conversationId;
    if (!id) throw new Error("No video session was started.");
    await apiRequest(`/api/v1/interviews/${interviewId}/video-complete`, {
      method: "POST",
      body: JSON.stringify({conversation_id: id})
    });
    sessionStorage.removeItem("videoConversationId");
    sessionStorage.removeItem("videoConversationInterviewId");
    window.location.href = "/result";
  } catch (error) {
    finishButton.disabled = false;
    showStatus(error.message, "danger");
  }
}

async function startHostedSession() {
  if (!profileConsent.checked) {
    showStatus("Consent is required before starting a Beyond Presence video call.", "warning");
    return;
  }
  hostedStartButton.disabled = true;
  showStatus("Preparing Priya for your interview…");
  try {
    const session = await apiRequest(`/api/v1/interviews/${interviewId}/hosted-video-session`, {
      method: "POST",
      body: JSON.stringify({profile_consent: true})
    });
    const frame = document.createElement("iframe");
    frame.src = session.managed_agent_url;
    frame.title = "Priya, AI video interviewer";
    frame.allow = "microphone; camera; fullscreen; autoplay";
    frame.allowFullscreen = true;
    managedFrame.replaceChildren(frame);
    managedFrame.classList.remove("d-none");
    hostedSessionStarted = true;
    hostedStartButton.classList.add("d-none");
    hostedFinishButton.disabled = false;
    showStatus("Priya is ready. Start the embedded call and allow microphone access.", "success");
  } catch (error) {
    hostedStartButton.disabled = false;
    showStatus(error.message, "danger");
  }
}

async function finishHostedSession() {
  hostedFinishButton.disabled = true;
  showStatus("Checking that the hosted call has ended and loading its transcript…");
  try {
    await apiRequest(`/api/v1/interviews/${interviewId}/hosted-video-complete`, {
      method: "POST"
    });
    sessionStorage.removeItem("videoConversationId");
    sessionStorage.removeItem("videoConversationInterviewId");
    window.location.href = "/result";
  } catch (error) {
    hostedFinishButton.disabled = false;
    showStatus(error.message, "danger");
  }
}

async function deleteInterview(deleteButton) {
  const confirmed = confirm(
    "Delete the local interview and resume? Any Beyond Presence conversation transcript must be managed separately in your Beyond Presence account."
  );
  if (!confirmed) return;
  deleteButton.disabled = true;
  try {
    if (room && connected) await room.disconnect();
    await apiRequest(`/api/v1/interviews/${interviewId}`, {method: "DELETE"});
    sessionStorage.clear();
    window.location.href = "/";
  } catch (error) {
    deleteButton.disabled = false;
    showStatus(error.message, "danger");
  }
}

connectButton.addEventListener("click", connect);
deleteButton.addEventListener("click", () => deleteInterview(deleteButton));
hostedDeleteButton.addEventListener("click", () => deleteInterview(hostedDeleteButton));
hostedStartButton.addEventListener("click", startHostedSession);
hostedFinishButton.addEventListener("click", finishHostedSession);
profileConsent.addEventListener("change", () => {
  hostedStartButton.disabled = !profileConsent.checked || hostedSessionStarted;
  if (!connected && !conversationId) connectButton.disabled = !profileConsent.checked;
});
disconnectButton.addEventListener("click", disconnect);
finishButton.addEventListener("click", finish);

if (!interviewId) {
  showStatus("Interview details were not found. Start a new interview first.", "danger");
  connectButton.disabled = true;
} else {
  fetch("/api/v1/video/configuration")
    .then(async (response) => {
      const config = await response.json();
      if (!response.ok) throw new Error(config.detail || "Could not read video configuration.");
      return config;
    })
    .then((config) => {
      showStatus(config.message, config.enabled ? "success" : "warning");
      if (config.enabled) {
        callPanel.classList.remove("d-none");
        managedCall.classList.remove("d-none");
        connectButton.textContent = "Connect via Growth-plan LiveKit";
        if (conversationId) {
          connectButton.disabled = true;
          showStatus(
            "An unfinished video session was found. Finish it to generate your report.",
            "warning"
          );
        }
      } else {
        setupPanel.classList.remove("d-none");
        connectButton.disabled = true;
      }
    })
    .catch((error) => showStatus(error.message, "danger"));
}

window.addEventListener("beforeunload", () => {
  if (room && connected) room.disconnect();
});
