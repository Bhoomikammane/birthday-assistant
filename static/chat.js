// =====================================
// ELEMENTS
// =====================================

const chatBox = document.getElementById("chat-box");

const input = document.getElementById("user-input");

const sendButton = document.getElementById("send-btn");

const micButton = document.getElementById("mic-btn");

const speakBack = document.getElementById("speakBack");

const voiceStatus = document.getElementById("voice-status");

const resetButton = document.getElementById("reset-btn");

let recognition = null;

let isListening = false;

let isSending = false;


// =====================================
// TIME
// =====================================

function getTime() {

    return new Date().toLocaleTimeString(
        "en-IN",
        {
            hour: "2-digit",
            minute: "2-digit"
        }
    );

}


// =====================================
// ADD MESSAGE
// =====================================

function addMessage(text, sender) {

    const message = document.createElement("div");

    message.className =
        sender === "user"
            ? "message user-message"
            : "message bot-message";


    const avatar = document.createElement("div");

    avatar.className = "avatar";

    avatar.textContent =
        sender === "user" ? "😊" : "🎂";


    const content = document.createElement("div");

    content.className = "message-content";


    const messageText = document.createElement("div");

    messageText.textContent = text;


    const timestamp = document.createElement("div");

    timestamp.className = "timestamp";

    timestamp.textContent = getTime();


    content.appendChild(messageText);

    content.appendChild(timestamp);


    if (sender === "user") {

        message.appendChild(avatar);

        message.appendChild(content);

    } else {

        message.appendChild(avatar);

        message.appendChild(content);

    }


    chatBox.appendChild(message);

    chatBox.scrollTop = chatBox.scrollHeight;

}


// =====================================
// CLEAN EMOJIS BEFORE SPEAKING
// =====================================

function cleanForSpeech(text) {

    return text

        .replace(
            /[\p{Extended_Pictographic}\uFE0F\u200D]/gu,
            ""
        )

        .replace(/\s+/g, " ")

        .trim();

}


// =====================================
// TEXT TO SPEECH
// =====================================

function speakResponse(text) {

    if (!speakBack.checked) {

        return;

    }

    if (!("speechSynthesis" in window)) {

        voiceStatus.textContent =
            "Speech output is not supported.";

        return;

    }

    const cleanText = cleanForSpeech(text);

    if (!cleanText) {

        return;

    }

    speechSynthesis.cancel();

    const speech = new SpeechSynthesisUtterance(cleanText);

    speech.lang = "en-IN";

    speech.rate = 0.95;

    speech.pitch = 1;

    speech.onstart = function () {

        voiceStatus.textContent = "Reading response aloud...";

    };

    speech.onend = function () {

        voiceStatus.textContent = "Voice assistant ready.";

    };

    speechSynthesis.speak(speech);

}


// =====================================
// TYPING INDICATOR
// =====================================

function showTyping() {

    const typing = document.createElement("div");

    typing.id = "typing-indicator";

    typing.className = "message bot-message";

    typing.textContent = "🎂 thinking...";

    chatBox.appendChild(typing);

    chatBox.scrollTop = chatBox.scrollHeight;

}


function removeTyping() {

    const typing =
        document.getElementById("typing-indicator");

    if (typing) {

        typing.remove();

    }

}


// =====================================
// SEND MESSAGE TO FLASK
// =====================================

async function sendMessage() {

    const message = input.value.trim();

    if (!message || isSending) {

        return;

    }

    isSending = true;

    sendButton.disabled = true;

    addMessage(message, "user");

    input.value = "";

    showTyping();

    voiceStatus.textContent = "Connecting...";


    try {

        const response = await fetch("/chat", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({
                message: message
            })

        });


        const data = await response.json();

        removeTyping();


        if (!response.ok) {

            throw new Error(
                data.error ||
                data.answer ||
                "Gemini request failed."
            );

        }


        const answer =
            data.answer ||
            data.reply ||
            "Gemini returned an empty response.";


        addMessage(answer, "bot");

        speakResponse(answer);

        voiceStatus.textContent =
            "Response received successfully.";

    }

    catch (error) {

        removeTyping();

        addMessage(
            "Gemini connection error: " + error.message,
            "bot"
        );

        voiceStatus.textContent =
            "Gemini connection failed. Check the terminal.";

        console.error("Chat error:", error);

    }

    finally {

        isSending = false;

        sendButton.disabled = false;

        input.focus();

    }

}


// =====================================
// VOICE RECOGNITION
// =====================================

function startListening() {

    const SpeechRecognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;


    if (!SpeechRecognition) {

        addMessage(
            "Speech recognition is not supported in this browser. Please use Chrome or Edge.",
            "bot"
        );

        return;

    }


    if (isListening) {

        recognition.stop();

        return;

    }


    recognition = new SpeechRecognition();

    recognition.lang = "en-IN";

    recognition.continuous = false;

    recognition.interimResults = true;

    recognition.maxAlternatives = 1;


    isListening = true;

    micButton.textContent = "⏹ Stop";

    voiceStatus.textContent = "Listening... Speak now.";


    recognition.onresult = function (event) {

        let transcript = "";

        for (
            let i = event.resultIndex;
            i < event.results.length;
            i++
        ) {

            transcript += event.results[i][0].transcript;

        }


        input.value = transcript;

        if (event.results[event.results.length - 1].isFinal) {

            voiceStatus.textContent =
                "Recognized: " + transcript;

            recognition.stop();

            setTimeout(function () {

                sendMessage();

            }, 400);

        }

    };


    recognition.onerror = function (event) {

        voiceStatus.textContent =
            "Voice error: " + event.error;

        isListening = false;

        micButton.textContent = "🎤 Speak";

    };


    recognition.onend = function () {

        isListening = false;

        micButton.textContent = "🎤 Speak";

    };


    try {

        recognition.start();

    }

    catch (error) {

        isListening = false;

        micButton.textContent = "🎤 Speak";

        voiceStatus.textContent =
            "Could not start microphone: " + error.message;

    }

}


// =====================================
// RESET CONVERSATION
// =====================================

async function resetConversation() {

    const confirmReset = confirm(
        "Are you sure you want to reset the conversation?"
    );

    if (!confirmReset) {

        return;

    }


    speechSynthesis.cancel();

    if (recognition && isListening) {

        recognition.stop();

    }


    try {

        const response = await fetch("/reset", {

            method: "POST"

        });


        const data = await response.json();

        chatBox.innerHTML = "";

        addMessage(
            data.answer || "Conversation reset successfully!",
            "bot"
        );

        voiceStatus.textContent =
            "Conversation reset.";

    }

    catch (error) {

        addMessage(
            "Unable to reset conversation.",
            "bot"
        );

    }

}


// =====================================
// EVENT LISTENERS
// =====================================

sendButton.addEventListener(
    "click",
    sendMessage
);


micButton.addEventListener(
    "click",
    startListening
);


resetButton.addEventListener(
    "click",
    resetConversation
);


input.addEventListener(
    "keydown",
    function (event) {

        if (event.key === "Enter") {

            sendMessage();

        }

    }
);


// =====================================
// QUICK QUESTIONS
// =====================================

document.querySelectorAll(".quick-btn").forEach(
    button => {

        button.addEventListener("click", function () {

            input.value = this.dataset.question;

            sendMessage();

        });

    }
);


// =====================================
// SPEECH OUTPUT SETTINGS
// =====================================

speakBack.addEventListener(
    "change",
    function () {

        if (!this.checked) {

            speechSynthesis.cancel();

            voiceStatus.textContent =
                "Voice output is turned off.";

        } else {

            voiceStatus.textContent =
                "Voice output is turned on.";

        }

    }
);