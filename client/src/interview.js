 // interview.js

    // Get API URLs from environment variables
    const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
    const API_BASE_WS_URL = import.meta.env.VITE_API_BASE_WS_URL || 'ws://localhost:8000';

    export class InterviewManager {
        constructor(interviewId, onMessage, onProctorEvent) {
            this.interviewId = interviewId;
            this.onMessage = onMessage;
            this.onProctorEvent = onProctorEvent;
            this.ws = null;
            this.sttWs = null; // WebSocket for Google Cloud STT
            this.mediaRecorder = null;
            this.recordedChunks = [];
            this.stream = null;
            this.videoElement = null;
            this.canvasElement = null;
            this.proctorInterval = null;
            this.violationCleanupInterval = null;
            this.audioContext = null;
            this.audioProcessor = null;
        }

        async init(videoElement, canvasElement) {
            this.videoElement = videoElement;
            this.canvasElement = canvasElement;

            try {
                // Get media stream
                this.stream = await navigator.mediaDevices.getUserMedia({
                    video: {
                        width: { ideal: 1280 },
                        height: { ideal: 720 }
                    },
                    audio: {
                        echoCancellation: true,
                        noiseSuppression: true,
                        sampleRate: 44100
                    }
                });

                // Set video source
                if (videoElement) {
                    videoElement.srcObject = this.stream;
                    // Ensure video plays
                    videoElement.onloadedmetadata = () => {
                        videoElement.play().catch(err => {
                            console.error("Video play error:", err);
                        });
                    };
                }

                // Connect WS
                this.ws = new WebSocket(`${API_BASE_WS_URL}/ws/interview/${this.interviewId}`);
                this.ws.onmessage = (event) => {
                    const data = JSON.parse(event.data);
                    this.onMessage(data);
                };

                this.ws.onerror = (error) => {
                    console.error("WebSocket error:", error);
                };

                // Start Proctoring Loop
                this.startProctoring();

            } catch (err) {
                console.error("Error initializing media:", err);
                throw err;
            }
        }

        startRecording(language = 'en-US') {
            if (!this.stream) {
                console.error("No stream available for recording");
                return;
            }

            this.recordedChunks = [];

            // Check for supported mime types
            let mimeType = 'video/webm;codecs=vp9';
            if (!MediaRecorder.isTypeSupported(mimeType)) {
                mimeType = 'video/webm;codecs=vp8';
                if (!MediaRecorder.isTypeSupported(mimeType)) {
                    mimeType = 'video/webm';
                }
            }

            this.mediaRecorder = new MediaRecorder(this.stream, {
                mimeType: mimeType,
                videoBitsPerSecond: 2500000
            });

            this.mediaRecorder.ondataavailable = (event) => {
                if (event.data && event.data.size > 0) {
                    this.recordedChunks.push(event.data);
                }
            };

            this.mediaRecorder.onerror = (event) => {
                console.error("MediaRecorder error:", event);
            };

            this.mediaRecorder.start(100); // Collect data every 100ms
            console.log("Recording started");

            // Start Google Cloud Speech-to-Text via WebSocket
            this.startGoogleCloudSTT(language);
        }

        startSpeechRecognition(language = 'en-US') {
            // Check if browser supports Web Speech API
            const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

            if (!SpeechRecognition) {
                console.warn("Speech Recognition not supported in this browser");
                return;
            }

            this.recognition = new SpeechRecognition();
            this.recognition.continuous = true;
            this.recognition.interimResults = true;
            this.recognition.maxAlternatives = 1;

            // Map language codes for speech recognition
            const langMap = {
                'tamil': 'ta-IN',
                'hindi': 'hi-IN',
                'english': 'en-US',
                'telugu': 'te-IN',
                'kannada': 'kn-IN',
                'marathi': 'mr-IN'
            };

            this.recognition.lang = langMap[language.toLowerCase()] || language || 'en-US';
            console.log(`Speech recognition language set to: ${this.recognition.lang}`);

            this.recognition.onresult = (event) => {
                try {
                    for (let i = event.resultIndex; i < event.results.length; i++) {
                        const transcript = event.results[i][0].transcript;

                        if (event.results[i].isFinal) {
                            console.log(`Final transcript: ${transcript}`);
                            
                            // Send final transcript to callback (for UI display)
                            this.onMessage({
                                type: 'transcript_update',
                                text: transcript,
                                is_final: true,
                                timestamp: new Date().toISOString()
                            });

                            // Send to main WebSocket (for database storage)
                            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                                this.ws.send(JSON.stringify({
                                    type: 'transcript_chunk',
                                    interview_id: this.interviewId,
                                    text: transcript,
                                    is_final: true,
                                    timestamp: new Date().toISOString()
                                }));
                            }
                            
                            // Also send to STT WebSocket (for coordination)
                            if (this.sttWs && this.sttWs.readyState === WebSocket.OPEN) {
                                this.sttWs.send(JSON.stringify({
                                    type: 'transcript',
                                    text: transcript,
                                    is_final: true,
                                    timestamp: new Date().toISOString()
                                }));
                            }
                        } else {
                            // Send interim transcript to callback (for UI display only)
                            this.onMessage({
                                type: 'transcript_update',
                                text: transcript,
                                is_final: false,
                                timestamp: new Date().toISOString()
                            });
                        }
                    }
                } catch (err) {
                    console.error("Error processing speech result:", err);
                }
            };

            this.recognition.onerror = (event) => {
                console.error("Speech recognition error:", event.error);

                // Auto-restart on certain errors
                if (event.error === 'no-speech' || event.error === 'audio-capture') {
                    console.log("Attempting to restart speech recognition...");
                    setTimeout(() => {
                        if (this.recognition && this.mediaRecorder && this.mediaRecorder.state === 'recording') {
                            try {
                                this.recognition.start();
                                console.log("Speech recognition restarted");
                            } catch (err) {
                                console.error("Failed to restart recognition:", err);
                            }
                        }
                    }, 1000);
                }
            };

            this.recognition.onend = () => {
                console.log("Speech recognition ended");

                // Auto-restart if still recording
                if (this.mediaRecorder && this.mediaRecorder.state === 'recording') {
                    console.log("Auto-restarting speech recognition...");
                    try {
                        this.recognition.start();
                        console.log("Speech recognition restarted automatically");
                    } catch (err) {
                        console.error("Failed to auto-restart recognition:", err);
                    }
                }
            };

            try {
                this.recognition.start();
                console.log("Speech recognition started successfully");
            } catch (err) {
                console.error("Error starting speech recognition:", err);
                // Retry once after a short delay
                setTimeout(() => {
                    try {
                        this.recognition.start();
                        console.log("Speech recognition started on retry");
                    } catch (retryErr) {
                        console.error("Failed to start recognition on retry:", retryErr);
                    }
                }, 500);
            }
        }

        startGoogleCloudSTT(language = 'english') {

    // Map language names
    const langMap = {
        tamil: 'tamil',
        hindi: 'hindi',
        english: 'english',
        telugu: 'telugu',
        kannada: 'kannada',
        marathi: 'marathi',
        malayalam: 'malayalam'
    };

    const mappedLanguage = langMap[language.toLowerCase()] || 'english';
    console.log(`🎙️ Starting Google Cloud STT, language: ${mappedLanguage}`);

    // Connect to STT WebSocket
    this.sttWs = new WebSocket(
        `${API_BASE_WS_URL}/ws/stt/${this.interviewId}?language=${mappedLanguage}`
    );

    this.sttWs.onopen = () => {
        console.log('✓ Google Cloud STT WebSocket connected');

        // Send start signal
        this.sttWs.send(
            JSON.stringify({
                type: 'start',
                language: mappedLanguage
            })
        );

        // Set up audio streaming
        this.startAudioStreaming();
    };

    this.sttWs.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);

            if (data.type === 'transcript_update') {
                console.log(
                    `${data.is_final ? '✓' : '...'} ${data.text}`
                );

                // Send to UI via callback
                if (this.onMessage) {
                    this.onMessage({
                        type: 'transcript_update',
                        text: data.text,
                        is_final: data.is_final,
                        confidence: data.confidence
                    });
                }
            } else if (data.type === 'started') {
                console.log('✓ Google Cloud STT active');
            } else if (data.type === 'error') {
                console.error('❌ STT Error:', data.message);
            }
        } catch (err) {
            console.error('Error processing STT message:', err);
        }
    };

    this.sttWs.onerror = (error) => {
        console.error('❌ STT WebSocket error:', error);
    };

    this.sttWs.onclose = () => {
        console.log('🔌 STT WebSocket closed');
        this.stopAudioStreaming();
    };
}


startAudioStreaming() {
    try {
        // Create audio context with optimal settings for STT
        this.audioContext = new (window.AudioContext || window.webkitAudioContext)({
            sampleRate: 16000 // Google Cloud STT prefers 16kHz
        });

        // Get audio track from stream
        const audioTrack = this.stream.getAudioTracks()[0];
        const audioStream = new MediaStream([audioTrack]);

        // Create source from stream
        const source = this.audioContext.createMediaStreamSource(audioStream);

        // Larger buffer size for better audio quality
        const bufferSize = 8192;
        this.audioProcessor = this.audioContext.createScriptProcessor(
            bufferSize,
            1,
            1
        );

        // Audio buffer to accumulate chunks
        this.audioBuffer = [];
        this.bufferSize = 16384; // ~1 second buffer

        this.audioProcessor.onaudioprocess = (e) => {
            if (
                this.sttWs &&
                this.sttWs.readyState === WebSocket.OPEN
            ) {
                const inputData = e.inputBuffer.getChannelData(0);

                // Convert Float32Array to Int16Array (PCM)
                const pcmData = new Int16Array(inputData.length);

                for (let i = 0; i < inputData.length; i++) {
                    const s = Math.max(-1, Math.min(1, inputData[i]));
                    pcmData[i] =
                        s < 0
                            ? Math.max(-32768, s * 32768)
                            : Math.min(32767, s * 32767);
                }

                // Accumulate buffer
                this.audioBuffer.push(pcmData);

                // Send when buffer is large enough
                if (
                    this.audioBuffer.length * pcmData.length >=
                    this.bufferSize
                ) {
                    const totalLength = this.audioBuffer.reduce(
                        (sum, arr) => sum + arr.length,
                        0
                    );

                    const combined = new Int16Array(totalLength);
                    let offset = 0;

                    for (const arr of this.audioBuffer) {
                        combined.set(arr, offset);
                        offset += arr.length;
                    }

                    this.sttWs.send(combined.buffer);
                    this.audioBuffer = [];
                }
            }
        };

        // Connect nodes
        source.connect(this.audioProcessor);
        this.audioProcessor.connect(this.audioContext.destination);

        console.log('🎵 Audio streaming started with optimized settings');
    } catch (err) {
        console.error('Error starting audio streaming:', err);
    }
}


stopAudioStreaming() {
    // Send remaining buffered audio
    if (
        this.audioBuffer &&
        this.audioBuffer.length > 0 &&
        this.sttWs &&
        this.sttWs.readyState === WebSocket.OPEN
    ) {
        const totalLength = this.audioBuffer.reduce(
            (sum, arr) => sum + arr.length,
            0
        );

        if (totalLength > 0) {
            const combined = new Int16Array(totalLength);
            let offset = 0;

            for (const arr of this.audioBuffer) {
                combined.set(arr, offset);
                offset += arr.length;
            }

            this.sttWs.send(combined.buffer);
        }

        this.audioBuffer = [];
    }

    if (this.audioProcessor) {
        this.audioProcessor.disconnect();
        this.audioProcessor = null;
    }

    if (this.audioContext) {
        this.audioContext.close();
        this.audioContext = null;
    }

    console.log('🛑 Audio streaming stopped');
}


        stopSpeechRecognition() {
            if (this.recognition) {
                try {
                    this.recognition.stop();
                    console.log("Speech recognition stopped");
                } catch (err) {
                    console.error("Error stopping speech recognition:", err);
                }
            }


              // Stop Google Cloud STT

            if (this.sttWs && this.sttWs.readyState === WebSocket.OPEN) {

                this.sttWs.send(JSON.stringify({ type: 'stop' }));

                this.sttWs.close();

                this.sttWs = null;

            }

            

            this.stopAudioStreaming();


        }
        

        async stopRecording() {
            // Stop speech recognition
            this.stopSpeechRecognition();

            return new Promise((resolve, reject) => {
                if (!this.mediaRecorder) {
                    reject(new Error("No media recorder available"));
                    return;
                }

                this.mediaRecorder.onstop = () => {
                    const blob = new Blob(this.recordedChunks, { type: 'video/webm' });
                    console.log("Recording stopped, blob size:", blob.size);
                    resolve(blob);
                };

                this.mediaRecorder.stop();
            });
        }

        startProctoring() {
        console.log("🔍 Starting proctoring system...");

        // Track cursor leaving window
        this.setupCursorTracking();

        // Proctoring interval - send frame every 2 seconds
        this.proctorInterval = setInterval(() => {
            if (!this.videoElement || !this.canvasElement) {
                console.warn("⚠️ Video or canvas not available for proctoring");
                return;
            }

            // Ensure video has started streaming
            if (this.videoElement.readyState < 2) {
                console.log("⏳ Waiting for video stream...");
                return;
            }

            const ctx = this.canvasElement.getContext('2d');

            // Dynamically resize canvas to match video stream resolution
            const vw = this.videoElement.videoWidth;
            const vh = this.videoElement.videoHeight;

            if (vw === 0 || vh === 0) {
                console.log("⏳ Video dimensions not ready yet...");
                return;
            }

            console.log("Video currentimestamp:", this.videoElement.currentTime);
            console.log("Video paused", this.videoElement.paused);
            console.log("video readystate", this.videoElement.readyState);

            if (this.videoElement.paused) {
                console.log("Warning: Video is paused, please check this ....");
                this.videoElement.play().catch(e => console.error("play error:", e));
                return;
            }

            if (this.canvasElement.width !== vw || this.canvasElement.height !== vh) {
                this.canvasElement.width = vw;
                this.canvasElement.height = vh;
            }
            // Clear canvas before drawing new frame
            ctx.clearRect(0, 0, vw, vh);
            // Draw the LIVE frame from the webcam
            ctx.drawImage(this.videoElement, 0, 0, vw, vh);

            // Convert current frame to base64
            const frameDataUrl = this.canvasElement.toDataURL("image/jpeg", 0.8);

            // Send to backend
            fetch(`${API_BASE_URL}/api/interviews/${this.interviewId}/proctor/event`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    event_type: 'frame_check',
                    confidence: 1.0,
                    notes: 'Frame analysis',
                    frame_base64: frameDataUrl
                })
            })
            .then(res => res.json())
            .then(data => {
                console.log("📊 Backend response:", data);

                // Violations from backend
                if (data.violations && data.violations.length > 0) {
                    data.violations.forEach(violation => {
                        this.onProctorEvent({
                            type: violation.type,
                            severity: violation.severity,
                            confidence: violation.confidence,
                            notes: violation.notes,
                            timestamp: new Date().toISOString()
                        });
                    });
                }

                if (data.should_terminate) {
                    console.log("🚨 Interview terminated due to violations");
                    this.onProctorEvent({
                        type: 'interview_terminated',
                        severity: 'critical',
                        confidence: 1.0,
                        notes: 'Critical violations detected - interview terminated',
                        timestamp: new Date().toISOString()
                    });

                    this.stopProctoring();
                }
            })
            .catch(err => {
                console.error("❌ Backend error:", err);
            });

        }, 2000); // Every 2 seconds
        }

        stopProctoring() {
            if (this.proctorInterval) {
                clearInterval(this.proctorInterval);
                this.proctorInterval = null;
                console.log("🛑 Proctoring stopped");
            }
        }

        setupCursorTracking() {
            // Initialize cursor violation tracking
            this.cursorViolations = [];
            this.cursorLeftWindow = false;
            this.windowFocused = true;

            // Periodically clean up old violations (every 5 seconds)
            this.violationCleanupInterval = setInterval(() => {
                this.cleanupOldViolations();
            }, 3000);

            // Track when cursor leaves the window
            const handleMouseLeave = () => {
                if (!this.cursorLeftWindow) {
                    this.cursorLeftWindow = true;
                    const timestamp = Date.now();

                    console.log("⚠️ Cursor left window");

                    // Add violation to tracking array
                    this.cursorViolations.push(timestamp);

                    // Clean up violations older than 30 seconds
                    this.cleanupOldViolations();

                    // Check if we've hit the threshold (3 violations in 30 seconds)
                    if (this.cursorViolations.length >= 3) {
                        console.log("🚨 CRITICAL: 3 cursor violations in 30 seconds");
                        this.onProctorEvent({
                            type: 'cursor_left',
                            confidence: 1.0,
                            notes: `Multiple cursor violations detected (${this.cursorViolations.length} in 30 seconds)`,
                            severity: 'critical',
                            timestamp: new Date().toISOString()
                        });
                    } else {
                        this.onProctorEvent({
                            type: 'cursor_left',
                            confidence: 1.0,
                            notes: `Cursor moved outside interview window (${this.cursorViolations.length}/3 violations)`,
                            severity: 'warning',
                            timestamp: new Date().toISOString()
                        });
                    }
                }
            };

            const handleMouseEnter = () => {
                if (this.cursorLeftWindow) {
                    this.cursorLeftWindow = false;
                    console.log("Cursor returned to window");
                }
            };

            // Track window focus/blur
            const handleWindowBlur = () => {
                if (this.windowFocused) {
                    this.windowFocused = false;
                    console.log("⚠️ Window lost focus");
                    this.onProctorEvent({
                        type: 'window_blur',
                        confidence: 1.0,
                        notes: 'Interview window lost focus',
                        severity: 'warning',
                        timestamp: new Date().toISOString()
                    });
                }
            };

            const handleWindowFocus = () => {
                if (!this.windowFocused) {
                    this.windowFocused = true;
                    console.log("✅ Window regained focus");
                }
            };

            // Add event listeners
            document.addEventListener('mouseleave', handleMouseLeave);
            document.addEventListener('mouseenter', handleMouseEnter);
            window.addEventListener('blur', handleWindowBlur);
            window.addEventListener('focus', handleWindowFocus);

            // Store references for cleanup
            this.cursorTrackingListeners = {
                handleMouseLeave,
                handleMouseEnter,
                handleWindowBlur,
                handleWindowFocus
            };
        }

        cleanupOldViolations() {
            // Remove violations older than 30 seconds
            const now = Date.now();
            const thirtySecondsAgo = now - 30000;
            this.cursorViolations = this.cursorViolations.filter(timestamp => timestamp > thirtySecondsAgo);
        }

        cleanup() {
            this.stopSpeechRecognition();
            this.stopProctoring();

            if (this.stream) {
                this.stream.getTracks().forEach(track => track.stop());
            }
            if (this.ws) {
                this.ws.close();
            }
            if (this.violationCleanupInterval) {
                clearInterval(this.violationCleanupInterval);
            }
            if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
                this.mediaRecorder.stop();
            }

            // Clean up cursor tracking event listeners
            if (this.cursorTrackingListeners) {
                document.removeEventListener('mouseleave', this.cursorTrackingListeners.handleMouseLeave);
                document.removeEventListener('mouseenter', this.cursorTrackingListeners.handleMouseEnter);
                window.removeEventListener('blur', this.cursorTrackingListeners.handleWindowBlur);
                window.removeEventListener('focus', this.cursorTrackingListeners.handleWindowFocus);
            }
        }
    }

