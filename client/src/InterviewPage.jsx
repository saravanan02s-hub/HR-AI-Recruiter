import React, { useState, useEffect, useRef } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { InterviewManager } from './interview';
import LanguageSelection from './components/LanguageSelection';
import MicVisualizer from './components/MicVisualizer';
import { getApiUrl, API_BASE_WS_URL } from './config/api';
import { cleanTranscriptMultilingual } from './utils/transcriptCleaner';
import './interview.css';
import { AlertTriangle, Mic, Video, Eye, Users, Smartphone } from 'lucide-react';

const InterviewPage = () => {
    const location = useLocation();
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const token = searchParams.get('token');
    const applicationContext = location.state || {};

    const [loadingToken, setLoadingToken] = useState(!!token && token.length > 0);
    const [tokenError, setTokenError] = useState(null);
    const [tokenData, setTokenData] = useState(null);

    // Fetch candidate data from token if present
    useEffect(() => {
        const fetchCandidateData = async () => {
            if (!token || token.length === 0) {
                console.log('ℹ️ No token provided, proceeding without validation');
                setLoadingToken(false);
                return;
            }

            console.log('🔍 Validating token:', token);

            try {
                const response = await fetch(getApiUrl(`/api/candidates/validate-invite/${token}`));
                
                console.log('📡 Validation response status:', response.status);
                
                if (response.ok) {
                    const data = await response.json();
                    
                    console.log('📦 Validation data:', data);
                    
                    if (!data.can_take_assessment) {
                        setTokenError(data.message);
                        setLoadingToken(false);
                        return;
                    }
                    
                    console.log('✅ Token validated successfully');
                    console.log('👤 Candidate:', data.candidate_name);
                    console.log('📧 Email:', data.candidate_email);
                    console.log('💼 Job:', data.job_title);
                    console.log('🔑 Application ID:', data.application_id);
                    
                    // Store token data
                    setTokenData(data);
                    setLoadingToken(false);
                } else {
                    const errorData = await response.json();
                    console.error('❌ Validation failed:', errorData);
                    setTokenError(errorData.detail || 'Invalid or expired invite link');
                    setLoadingToken(false);
                }
            } catch (err) {
                console.error('❌ Error validating token:', err);
                setTokenError('Failed to validate invite link. Please check your connection.');
                setLoadingToken(false);
            }
        };
        
        fetchCandidateData();
    }, [token]);

    // Log received data for debugging
    useEffect(() => {
        if (!loadingToken && (applicationContext.candidateName || tokenData)) {
            console.log('📋 Interview Page - Context:', applicationContext);
            console.log('🎫 Token Data:', tokenData);
        }
    }, [loadingToken, applicationContext, tokenData]);

    // Start directly at language selection stage
    const [stage, setStage] = useState('languageSelection');
    
    // Store candidate info in state for reactive updates
    const [candidateName, setCandidateName] = useState(applicationContext.candidateName || '');
    const [candidateEmail, setCandidateEmail] = useState(applicationContext.candidateEmail || '');
    
    // Store candidate info in a ref so it's always up-to-date for interview start
    const candidateInfoRef = useRef({
        name: applicationContext.candidateName || '',
        email: applicationContext.candidateEmail || ''
    });
    
    // Update both state and ref when tokenData is loaded
    useEffect(() => {
        if (tokenData) {
            setCandidateName(tokenData.candidate_name);
            setCandidateEmail(tokenData.candidate_email);
            candidateInfoRef.current = {
                name: tokenData.candidate_name,
                email: tokenData.candidate_email
            };
            console.log('📝 Updated candidate info:', tokenData.candidate_name);
        }
    }, [tokenData]);
    
    const [selectedLanguage, setSelectedLanguage] = useState('english');
    const [applicationId, setApplicationId] = useState(applicationContext.applicationId || null);
    
    // Update applicationId when tokenData is loaded
    useEffect(() => {
        if (tokenData && !applicationId) {
            setApplicationId(tokenData.application_id);
            console.log('🔑 Updated application ID:', tokenData.application_id);
        }
    }, [tokenData, applicationId]);
    
    const [interviewId, setInterviewId] = useState(null);
    const [status, setStatus] = useState('ready');
    const [currentQuestion, setCurrentQuestion] = useState(null);
    const [transcript, setTranscript] = useState([]);
    const [alerts, setAlerts] = useState([]);
    const [timeLeft, setTimeLeft] = useState(0);
    const [deviceStatus, setDeviceStatus] = useState({ video: false, audio: false });
    const [proctorStatus, setProctorStatus] = useState({
        faceDetected: true,
        eyeTracking: true,
        deviceCheck: true
    });
    const [totalQuestions, setTotalQuestions] = useState(5);
    const [consentAccepted, setConsentAccepted] = useState(false);
    const [isPlayingAudio, setIsPlayingAudio] = useState(false);
    const [warningCount, setWarningCount] = useState(0);
    const [popupQueue, setPopupQueue] = useState([]);
    const [currentPopup, setCurrentPopup] = useState(null);

    const videoRef = useRef(null);
    const canvasRef = useRef(null);
    const managerRef = useRef(null);
    const streamRef = useRef(null);
    const audioRef = useRef(null);
    const popupTimeoutRef = useRef(null);

    // Function to capture photo from video stream (silent, no animation)
    const capturePhoto = async (interviewId) => {
        try {
            if (!videoRef.current || !canvasRef.current) {
                console.error('Video or canvas ref not available');
                return false;
            }

            const video = videoRef.current;
            const canvas = canvasRef.current;
            
            // Set canvas size to match video
            canvas.width = video.videoWidth || 640;
            canvas.height = video.videoHeight || 480;
            
            // Draw current video frame to canvas
            const ctx = canvas.getContext('2d');
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            
            // Convert to base64 JPEG
            const photoBase64 = canvas.toDataURL('image/jpeg', 0.8);
            
            console.log('📸 Capturing candidate photo...');
            
            // Send to backend
            const response = await fetch(getApiUrl(`/api/interviews/${interviewId}/capture-photo`), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ photo_base64: photoBase64 })
            });
            
            if (response.ok) {
                const data = await response.json();
                console.log('✅ Photo captured successfully:', data.photo_path);
                return true;
            } else {
                console.error('❌ Failed to capture photo:', await response.text());
                return false;
            }
        } catch (err) {
            console.error('❌ Error capturing photo:', err);
            return false;
        }
    };

    const handleLanguageSelect = (language) => {
        console.log('🌍 Language selected:', language);
        setSelectedLanguage(language);
        setConsentAccepted(false);
        console.log(' Language state updated to:', language);
        // Move to consent stage before device check
        setTimeout(() => {
            console.log('⏭️ Proceeding to consent with language:', language);
            setStage('consent');
        }, 300);
    };

    const handleConsentContinue = () => {
        if (!consentAccepted) return;
        setStage('deviceCheck');
        initializeDevices();
    };

    const initializeDevices = async () => {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                video: { width: 1280, height: 720 },
                audio: true
            });
            streamRef.current = stream;

            if (videoRef.current) {
                videoRef.current.srcObject = stream;
                await videoRef.current.play();
            }

            const videoTrack = stream.getVideoTracks()[0];
            const audioTrack = stream.getAudioTracks()[0];

            setDeviceStatus({
                video: videoTrack && videoTrack.enabled,
                audio: audioTrack && audioTrack.enabled
            });

        } catch (err) {
            console.error("Device access error:", err);
            alert("Please allow camera and microphone access.");
        }
    };

    // Auto-initialize language selection if coming from application
    useEffect(() => {
        if (applicationId && stage === 'languageSelection') {
            // Language selection is now required before device check
        }
    }, [applicationId]);

    const fetchWarningCount = async (id) => {
        try {
            const res = await fetch(getApiUrl(`/api/interviews/${id}/proctor/warnings`));
            const data = await res.json();
            setWarningCount(data.warning_count || 0);
        } catch (err) {
            console.error('Failed to fetch warning count:', err);
        }
    };

    const startInterviewSession = async () => {
        try {
            // Get candidate data from ref (most up-to-date)
            const candidateName = candidateInfoRef.current.name;
            const candidateEmail = candidateInfoRef.current.email;
            const appId = applicationId;
            
            console.log('🚀 Starting interview with:');
            console.log('  Name:', candidateName);
            console.log('  Email:', candidateEmail);
            console.log('  Application ID:', appId);
            
            if (!candidateName || !appId) {
                throw new Error('Missing candidate information. Please try again.');
            }
            
            const res = await fetch(getApiUrl('/api/interviews'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    candidate_name: candidateName,
                    candidate_email: candidateEmail,
                    application_id: appId
                })
            });
            const data = await res.json();
            setInterviewId(data.interview_id);
            
            console.log('✅ Interview created:', data.interview_id);

            // Capture candidate photo silently (no animation)
            await capturePhoto(data.interview_id);

            // Fetch initial warning count
            await fetchWarningCount(data.interview_id);

            managerRef.current = new InterviewManager(
                data.interview_id,
                handleWebSocketMessage,
                handleProctorEvent
            );

            managerRef.current.stream = streamRef.current;
            managerRef.current.videoElement = videoRef.current;
            managerRef.current.canvasElement = canvasRef.current;

            managerRef.current.ws = new WebSocket(`${API_BASE_WS_URL}/ws/interview/${data.interview_id}`);
            
            managerRef.current.ws.onopen = () => {
                console.log('✅ WebSocket connected for interview:', data.interview_id);
            };
            
            managerRef.current.ws.onmessage = (event) => {
                const msgData = JSON.parse(event.data);
                handleWebSocketMessage(msgData);
            };
            
            managerRef.current.ws.onerror = (error) => {
                console.error('❌ WebSocket error:', error);
            };
            
            managerRef.current.ws.onclose = () => {
                console.log('🔌 WebSocket closed');
            };

            managerRef.current.startProctoring();

            setStage('interview');

            // CRITICAL FIX: Re-attach video stream after React re-renders
            setTimeout(() => {
                if (videoRef.current && streamRef.current) {
                    console.log("Re-attaching video stream");
                    videoRef.current.srcObject = streamRef.current;
                    videoRef.current.play().catch(e => console.error("Video play error:", e));
                }
            }, 100);

            // Play greeting first
            await playGreeting(data.interview_id);

        } catch (err) {
            console.error("Failed to start interview:", err);
            alert("Failed to start interview: " + err.message);
        }
    };

    const playGreeting = async (id) => {
        try {
            console.log('🎤 Playing greeting for interview:', id);
            console.log('🌍 Selected language:', selectedLanguage);
            
            const res = await fetch(getApiUrl(`/api/interviews/${id}/greeting?language=${selectedLanguage}`));
            
            if (!res.ok) {
                throw new Error(`Greeting API returned ${res.status}`);
            }
            
            const data = await res.json();

            console.log("✅ Greeting received:", data.greeting);
            console.log("🔊 Audio data present:", !!data.audio);
            console.log("📏 Audio data length:", data.audio ? data.audio.length : 0);

            // Display greeting as current question
            setCurrentQuestion({
                text: data.greeting,
                seq: 0,
                isGreeting: true
            });

            setStatus('greeting');

            // Play greeting audio
            if (data.audio && audioRef.current) {
                try {
                    console.log("🎵 Converting audio from base64...");
                    const audioBlob = base64ToBlob(data.audio, 'audio/mp3');
                    const audioUrl = URL.createObjectURL(audioBlob);
                    
                    console.log("🎵 Audio URL created:", audioUrl);
                    console.log("🎵 Audio element:", audioRef.current);
                    
                    audioRef.current.src = audioUrl;
                    setIsPlayingAudio(true);

                    // Wait for audio to finish before starting questions
                    audioRef.current.onended = () => {
                        console.log("✅ Greeting audio finished");
                        setIsPlayingAudio(false);
                        // Start first question after greeting
                        setTimeout(() => {
                            console.log("➡️ Moving to first question");
                            getNextQuestion(id);
                        }, 1000);
                    };
                    
                    audioRef.current.onerror = (e) => {
                        console.error("❌ Audio playback error:", e);
                        console.error("Audio element state:", {
                            src: audioRef.current.src,
                            readyState: audioRef.current.readyState,
                            error: audioRef.current.error
                        });
                        setIsPlayingAudio(false);
                        setTimeout(() => {
                            getNextQuestion(id);
                        }, 1000);
                    };

                    console.log("▶️ Starting audio playback...");
                    await audioRef.current.play();
                    console.log("✅ Greeting TTS playing");
                } catch (e) {
                    console.error("❌ Greeting TTS play error:", e);
                    console.error("Error details:", e.message, e.name);
                    setIsPlayingAudio(false);
                    // Fallback: start questions anyway
                    setTimeout(() => {
                        console.log("⚠️ Fallback: Moving to questions after audio error");
                        getNextQuestion(id);
                    }, 3000);
                }
            } else {
                console.log("⚠️ No greeting audio or audio ref not available");
                console.log("  - Audio data:", !!data.audio);
                console.log("  - Audio ref:", !!audioRef.current);
                // Fallback: start questions anyway
                setTimeout(() => {
                    console.log("⚠️ Fallback: Moving to questions (no audio)");
                    getNextQuestion(id);
                }, 3000);
            }
        } catch (err) {
            console.error("❌ Error playing greeting:", err);
            console.error("Error stack:", err.stack);
            // Fallback: start questions anyway
            setTimeout(() => {
                console.log("⚠️ Fallback: Moving to questions after error");
                getNextQuestion(id);
            }, 1000);
        }
    };

    const getNextQuestion = async (id) => {
        try {
            console.log('🎯 Generating question with language:', selectedLanguage);
            const res = await fetch(getApiUrl(`/api/interviews/${id}/questions/generate`), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ count: 1, language: selectedLanguage, difficulty: 'Medium' })
            });
            const data = await res.json();
            console.log(" Question received:", data.question);
            console.log("📝 Question text:", data.question.text);
            setCurrentQuestion(data.question);
            setTotalQuestions(data.question.total_questions);

            setStatus('playing_question');
            setIsPlayingAudio(true);

            // Play audio if available
            if (data.question.audio && audioRef.current) {
                try {
                    console.log(" Audio data received");
                    const audioBlob = base64ToBlob(data.question.audio, 'audio/mp3');
                    const audioUrl = URL.createObjectURL(audioBlob);
                    audioRef.current.src = audioUrl;

                    // Start thinking time AFTER audio finishes
                    audioRef.current.onended = () => {
                        console.log(" Question TTS finished, starting thinking time");
                        setIsPlayingAudio(false);
                        setStatus('thinking');
                        // GRACE TIME DISABLED - Change to 10 to re-enable 10-second grace period
                        setTimeLeft(0);
                    };

                    await audioRef.current.play();
                    console.log(" TTS playing");
                } catch (e) {
                    console.error("❌ TTS play error:", e);
                    setIsPlayingAudio(false);
                    // Fallback: start thinking time anyway
                    setStatus('thinking');
                    // GRACE TIME DISABLED - Change to 10 to re-enable 10-second grace period
                    setTimeLeft(0);
                }
            } else {
                console.log("⚠️ No audio in response");
                setIsPlayingAudio(false);
                // Fallback: start thinking time anyway
                setStatus('thinking');
                // GRACE TIME DISABLED - Change to 10 to re-enable 10-second grace period
                setTimeLeft(0);
            }
        } catch (err) {
            console.error("Error getting question:", err);
            setIsPlayingAudio(false);
        }
    };

    const base64ToBlob = (base64, type) => {
        const binary = atob(base64);
        const array = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) {
            array[i] = binary.charCodeAt(i);
        }
        return new Blob([array], { type });
    };

    const handleWebSocketMessage = (msg) => {
        if (msg.type === 'transcript_update') {
            const cleanedText = cleanTranscriptMultilingual(msg.text);
    
            // 🔐 Ignore empty garbage after cleaning
            if (!cleanedText) return;
    
            setTranscript(prev => {
                // If it's a final transcript, add it
                if (msg.is_final) {
                    return [...prev, { text: cleanedText, isFinal: true }];
                } else {
                    // For interim results, replace the last interim or add new
                    const newTranscript = [...prev];
                    const lastIndex = newTranscript.length - 1;

                    if (lastIndex >= 0 && !newTranscript[lastIndex].isFinal) {
                        newTranscript[lastIndex] = { text: cleanedText, isFinal: false };
                    } else {
                        newTranscript.push({ text: cleanedText, isFinal: false });
                    }

                    return newTranscript;
                }
            });
        }
    };

    // Popup alert management functions
    const getPopupMessage = (eventType) => {
        const messages = {
            'no_face': 'No face detected',
            'multi_face': 'Multiple faces detected in frame',
            'device_detected': 'Electronic device detected',
            'cursor_left': 'WARNING: Multiple cursor violations detected',
            'window_blur': 'Window focus lost - please stay on this page',
            'no_eyes': 'Eyes not detected - please look at the camera',
            'eyes_partial': 'Eyes partially detected - please look directly at the camera'
        };
        return messages[eventType] || 'Proctoring violation detected';
    };

    const addPopupAlert = (event) => {
        const popup = {
            id: Date.now() + Math.random(),
            type: event.type,
            severity: event.severity,
            message: getPopupMessage(event.type),
            notes: event.notes,
            timestamp: new Date()
        };

        setPopupQueue(prev => [...prev, popup]);
    };

    const dismissCurrentPopup = () => {
        setCurrentPopup(null);
        if (popupTimeoutRef.current) {
            clearTimeout(popupTimeoutRef.current);
            popupTimeoutRef.current = null;
        }
    };

    const handleProctorEvent = (event) => {
        // Only add alerts for critical/warning events
        if (event.severity === 'critical' || event.severity === 'warning') {
            setAlerts(prev => {
                const newAlerts = [...prev, { ...event, timestamp: new Date() }];
                // Keep only last 10 alerts
                return newAlerts.slice(-10);
            });

            // Add to popup queue for critical/warning events
            addPopupAlert(event);
        }

        // Update proctoring status indicators based on detection results
        if (event.face_detected !== undefined) {
            setProctorStatus(prev => ({
                ...prev,
                faceDetected: event.face_detected,
                eyeTracking: event.eyes_detected !== undefined ? event.eyes_detected : prev.eyeTracking,
                deviceCheck: event.device_detected !== undefined ? !event.device_detected : prev.deviceCheck
            }));
        }

        // Handle specific event types
        if (event.type === 'no_face') {
            setProctorStatus(prev => ({ ...prev, faceDetected: false }));
        } else if (event.type === 'no_eyes' || event.type === 'eyes_partial') {
            setProctorStatus(prev => ({ ...prev, eyeTracking: false }));
        } else if (event.type === 'device_detected') {
            setProctorStatus(prev => ({ ...prev, deviceCheck: false }));
        } else if (event.type === 'all_clear') {
            setProctorStatus({
                faceDetected: true,
                eyeTracking: true,
                deviceCheck: true
            });
        }

        if (interviewId) {
            fetch(getApiUrl(`/api/interviews/${interviewId}/proctor/event`), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    event_type: event.type,
                    confidence: event.confidence,
                    notes: event.notes,
                    frame_base64: event.frame_base64
                })
            })
            .then(res => res.json())
            .then(data => {
                // Update warning count from server response
                if (data.warning_count !== undefined) {
                    setWarningCount(data.warning_count);
                }

                // Check if interview should be terminated
                if (data.should_terminate) {
                    console.log('🛑 Interview terminated due to violations');

                    // Stop recording if active
                    if (managerRef.current) {
                        managerRef.current.cleanup();
                    }

                    // Stop camera/mic
                    if (streamRef.current) {
                        streamRef.current.getTracks().forEach(track => track.stop());
                    }

                    // Redirect to termination page
                    navigate('/assessment-terminated', {
                        state: {
                            interviewId: interviewId,
                            violations: alerts
                        }
                    });
                    return;
                }

                // Handle server detection results
                if (data.detections && data.detections.length > 0) {
                    data.detections.forEach(detection => {
                        // Update status based on server detection
                        if (detection.face_detected !== undefined) {
                            setProctorStatus(prev => ({
                                ...prev,
                                faceDetected: detection.face_detected,
                                eyeTracking: detection.eyes_detected !== undefined ? detection.eyes_detected : prev.eyeTracking,
                                deviceCheck: detection.device_detected !== undefined ? !detection.device_detected : prev.deviceCheck
                            }));
                        }

                        // Add alerts for critical/warning events
                        if (detection.severity === 'critical' || detection.severity === 'warning') {
                            setAlerts(prev => {
                                const newAlerts = [...prev, { ...detection, timestamp: new Date() }];
                                return newAlerts.slice(-10);
                            });
                        }
                    });
                }
            })
            .catch(err => console.error('Proctor event error:', err));
        }
    };

    useEffect(() => {
        if (timeLeft > 0) {
            const timer = setInterval(() => setTimeLeft(t => t - 1), 1000);
            return () => clearInterval(timer);
        } else if (timeLeft === 0 && status === 'thinking') {
            startRecording();
        } else if (timeLeft === 0 && status === 'answering') {
            stopRecording();
        }
    }, [timeLeft, status]);

    const startRecording = () => {
        setStatus('answering');
        setTimeLeft(60);
        if (managerRef.current) {
            // Pass the selected interview language for STT
            managerRef.current.startRecording(selectedLanguage);
        }
    };

    const handleStopInterview = () => {
        if (!window.confirm('Are you sure you want to stop the interview? All your progress will be saved.')) {
            return;
        }

        // FORCE IMMEDIATE REDIRECT - Don't wait for anything
        // Stop camera/mic immediately
        if (streamRef.current) {
            streamRef.current.getTracks().forEach(track => track.stop());
        }

        // Stop recording immediately (don't await)
        if (managerRef.current) {
            try {
                managerRef.current.stopRecording();
            } catch (e) {
                console.log('Recording stop error:', e);
            }
        }

        // Complete interview in background (don't await)
        if (interviewId) {
            fetch(getApiUrl(`/api/interviews/${interviewId}/complete`), {
                method: 'POST'
            }).catch(e => console.log('Interview completion error:', e));
        }

        // IMMEDIATE REDIRECT - Don't wait for anything
        navigate('/');
    };

    const stopRecording = async () => {
        try {
            console.log('⏹️ Stopping recording...');
            setStatus('processing');
            
            if (!managerRef.current) {
                throw new Error('Interview manager not initialized');
            }
            
            const blob = await managerRef.current.stopRecording();
            
            if (!blob || blob.size === 0) {
                throw new Error('Recording blob is empty');
            }
            
            console.log('📦 Recording blob size:', blob.size);

            const formData = new FormData();
            formData.append('file', blob, 'answer.webm');
            formData.append('start_time', new Date().toISOString());
            formData.append('end_time', new Date().toISOString());

            console.log('📤 Uploading answer for question:', currentQuestion.id);
            console.log('📍 Interview ID:', interviewId);
            
            const uploadUrl = getApiUrl(`/api/interviews/${interviewId}/answers/${currentQuestion.id}/upload`);
            console.log('📍 Upload URL:', uploadUrl);
            
            const uploadRes = await fetch(uploadUrl, {
                method: 'POST',
                body: formData
            });

            console.log('📡 Upload response status:', uploadRes.status);

            if (!uploadRes.ok) {
                const errorText = await uploadRes.text();
                console.error('❌ Upload error response:', errorText);
                throw new Error(`Upload failed with status ${uploadRes.status}: ${errorText}`);
            }

            const uploadData = await uploadRes.json();
            console.log('✅ Answer uploaded:', uploadData);

            // Check if there are more questions
            const currentQuestionNum = currentQuestion.question_number || currentQuestion.seq || 1;
            console.log(`📊 Current question: ${currentQuestionNum}/${totalQuestions}`);
            console.log('📋 Current question object:', currentQuestion);

            if (currentQuestionNum < totalQuestions) {
                // More questions remaining
                console.log('➡️ Moving to next question...');
                setTranscript([]);
                await getNextQuestion(interviewId);
            } else {
                // All questions answered
                console.log('✅ All questions completed!');
                
                // Stop camera/mic first
                if (streamRef.current) {
                    streamRef.current.getTracks().forEach(track => track.stop());
                }

                // Navigate to readiness assessment page
                navigate('/readiness-assessment', {
                    state: { 
                        interviewId,
                        candidateName: candidateName
                    }
                });
            }
        } catch (error) {
            console.error('❌ Error in stopRecording:', error);
            console.error('Error stack:', error.stack);
            alert(`Failed to submit answer: ${error.message}\n\nPlease try again.`);
            setStatus('answering');
        }
    };

    // Popup queue management - display popups sequentially
    useEffect(() => {
        if (!currentPopup && popupQueue.length > 0) {
            // Show next popup from queue
            const nextPopup = popupQueue[0];
            setCurrentPopup(nextPopup);
            setPopupQueue(prev => prev.slice(1));

            // Auto-dismiss after 5 seconds
            popupTimeoutRef.current = setTimeout(() => {
                dismissCurrentPopup();
            }, 5000);
        }
    }, [currentPopup, popupQueue]);

    useEffect(() => {
        return () => {
            if (streamRef.current) {
                streamRef.current.getTracks().forEach(track => track.stop());
            }
            if (managerRef.current) {
                managerRef.current.cleanup();
            }
            if (popupTimeoutRef.current) {
                clearTimeout(popupTimeoutRef.current);
            }
        };
    }, []);

    return (
        <div className="app-container">
            {/* Enhanced Popup Alert System */}
            {currentPopup && (
                <div className={`popup-alert ${currentPopup.severity === 'critical' ? 'critical-alert' : 'warning-alert'}`}>
                    <AlertTriangle size={20} />
                    <div className="popup-alert-content">
                        <strong>{currentPopup.message}</strong>
                        {currentPopup.notes && <p>{currentPopup.notes}</p>}
                    </div>
                    <button
                        className="popup-close"
                        onClick={dismissCurrentPopup}
                        aria-label="Dismiss alert"
                    >
                        ×
                    </button>
                </div>
            )}

            <header className="app-header">
                <div className="logo">
                    
                    matrimony.com
                </div>
                <div className="header-right">
                    {candidateName && <div className="candidate-name">Candidate: {candidateName}</div>}
                    {stage === 'interview' && (
                        <div className={`warning-counter ${warningCount >= 3 ? 'warning-critical' : ''}`}>
                            Warnings: {warningCount}/3
                        </div>
                    )}
                </div>
            </header>

            {/* Stage 1: Details Form */}
            {/* {stage === 'details' && (
                <div className="stage-container">
                    <div className="details-form">
                        <h1>Welcome to the Interview</h1>
                        <p className="subtitle">Please enter your details to begin</p>

                        <form onSubmit={handleDetailsSubmit}>
                            <div className="form-group">
                                <label>
                                    <User size={18} />
                                    Full Name
                                </label>
                                <input
                                    type="text"
                                    required
                                    value={candidateInfo.name}
                                    onChange={(e) => setCandidateInfo({ ...candidateInfo, name: e.target.value })}
                                    placeholder="Enter your full name"
                                    className="form-input"
                                />
                            </div>

                            <div className="form-group">
                                <label>
                                    <Mail size={18} />
                                    Email Address
                                </label>
                                <input
                                    type="email"
                                    required
                                    value={candidateInfo.email}
                                    onChange={(e) => setCandidateInfo({ ...candidateInfo, email: e.target.value })}
                                    placeholder="your.email@example.com"
                                    className="form-input"
                                />
                            </div>

                            <button type="submit" className="btn btn-primary btn-full">
                                Continue to Language Selection
                            </button>
                        </form>
                    </div>
                </div>
            )} */}

            {/* Stage 2: Language Selection */}
            {loadingToken && (
                <div className="stage-container">
                    <div className="consent-card">
                        <div className="loading-spinner">
                            <div className="spinner"></div>
                        </div>
                        <h1>Validating Your Invite...</h1>
                        <p className="consent-intro">
                            Please wait while we verify your invitation link.
                        </p>
                    </div>
                </div>
            )}

            {tokenError && (
                <div className="stage-container">
                    <div className="consent-card">
                        <div className="error-icon">
                            <AlertTriangle size={64} color="#dc2626" />
                        </div>
                        <h1>Invalid Invite</h1>
                        <p className="consent-intro" style={{ color: '#dc2626' }}>
                            {tokenError}
                        </p>
                        <p className="consent-intro">
                            If you believe this is an error, please contact HR for assistance.
                        </p>
                    </div>
                </div>
            )}

            {!loadingToken && !tokenError && stage === 'languageSelection' && (
                <LanguageSelection
                    onLanguageSelect={handleLanguageSelect}
                    selectedLanguage={selectedLanguage}
                />
            )}

            {/* Stage 2.5: Consent / Guidelines */}
            {!loadingToken && !tokenError && stage === 'consent' && (
                <div className="stage-container">
                    <div className="consent-card">
                        <div className="consent-header">
                            <div className="consent-pill">Matrimony AI Recruit</div>
                            <h1>Welcome</h1>
                            <p className="consent-greeting">
                                Hi {candidateName || 'there'},
                            </p>
                            <p className="consent-intro">
                                Welcome, and thank you for taking the time to attend this interview. This will be a virtual, AI-conducted interview and is expected to take approximately 15 minutes to complete.
                            </p>
                        </div>

                        <div className="consent-body">
                            <p className="consent-note">Please note the following important points before we begin:</p>
                            <ul className="consent-list">
                                <li>The outcomes of this interview are for reference purposes only and do not constitute the final decision-making criterion.</li>
                                <li>You will be required to respond verbally to a series of questions.</li>
                                <li>Ensure you are in a quiet environment with minimal background noise.</li>
                                <li>Please check that you have a stable internet connection to avoid any interruptions during the interview.</li>
                                <li>This session will be recorded for assessment and evaluation purposes.</li>
                                <li>Try to speak clearly and confidently. You will have a few seconds to think before each question.</li>
                                <li>If you face any technical difficulties during the interview, you may be given the option to retry the question.</li>
                                <li>This interview is designed to assess your communication skills, problem-solving ability, and how you approach different professional scenarios.</li>
                            </ul>
                        </div>

                        <div className="consent-footer">
                            <label className="consent-checkbox">
                                <input
                                    type="checkbox"
                                    checked={consentAccepted}
                                    onChange={(e) => setConsentAccepted(e.target.checked)}
                                />
                                <span>I have read and agree to the guidelines above.</span>
                            </label>

                            <div className="consent-actions">
                                <button className="btn btn-secondary" onClick={() => setStage('languageSelection')}>
                                    Back
                                </button>
                                <button
                                    className="btn btn-primary btn-large"
                                    onClick={handleConsentContinue}
                                    disabled={!consentAccepted}
                                    aria-disabled={!consentAccepted}
                                >
                                    Continue
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {/* Stage 3: Device Check */}
            {!loadingToken && !tokenError && stage === 'deviceCheck' && (
                <div className="stage-container">
                    <div className="device-check">
                        <h1>Camera & Microphone Check</h1>
                        <p className="subtitle">Please ensure your camera and microphone are working properly</p>

                        <div className="preview-box">
                            <video ref={videoRef} autoPlay muted playsInline className="preview-video" />
                            <canvas ref={canvasRef} style={{ display: 'none' }} width="640" height="480" />
                        </div>

                        <div className="device-status">
                            <div className={`status-item ${deviceStatus.video ? 'status-ok' : 'status-error'}`}>
                                <Video size={20} />
                                <span>Camera: {deviceStatus.video ? '✓ Working' : '✗ Not Detected'}</span>
                            </div>

                            <div className={`status-item ${deviceStatus.audio ? 'status-ok' : 'status-error'}`}>
                                <Mic size={20} />
                                <span>Microphone: {deviceStatus.audio ? '✓ Working' : '✗ Not Detected'}</span>
                            </div>
                        </div>

                        {deviceStatus.video && deviceStatus.audio ? (
                            <button className="btn btn-primary btn-large" onClick={startInterviewSession}>
                                Start Interview
                            </button>
                        ) : (
                            <div>
                                <p className="error-message">Please allow camera and microphone access</p>
                                <button className="btn btn-secondary" onClick={initializeDevices}>
                                    Retry Device Access
                                </button>
                            </div>
                        )}
                    </div>
                </div>
            )}

            {/* Stage 4: Interview */}
            {!loadingToken && !tokenError && stage === 'interview' && (
                <div className="interview-container">
                    <div className="interview-main">
                        <div className="question-area">
                            <div className="question-header">
                                {currentQuestion?.isGreeting ? (
                                    <span className="question-label">WELCOME</span>
                                ) : (
                                    <span className="question-label">
                                        QUESTION {currentQuestion?.question_number || currentQuestion?.seq || '-'} / {totalQuestions}
                                    </span>
                                )}
                                {status === 'greeting' && (
                                    <span className="status-badge greeting"> Playing Greeting...</span>
                                )}
                                {status === 'playing_question' && (
                                    <span className="status-badge playing">🔊 Playing Question...</span>
                                )}
                                {status === 'thinking' && (
                                    <span className="status-badge thinking">⏱️ Thinking Time: {timeLeft}s</span>
                                )}
                                {status === 'answering' && (
                                    <span className="status-badge recording">🎙️ Recording: {timeLeft}s</span>
                                )}
                                {status === 'processing' && (
                                    <span className="status-badge processing">⚙️ Processing...</span>
                                )}
                            </div>
                            <div className="question-text">
                                {currentQuestion?.text || 'Loading...'}
                            </div>
                            {currentQuestion?.question_type && (
                                <div className="question-type-badge">
                                    {currentQuestion.question_type.toUpperCase()} QUESTION
                                </div>
                            )}
                        </div>

                        {/* LIVE TRANSCRIPT */}
		    {/*  <div className="answer-area">
                            <div className="answer-header">YOUR ANSWER</div>
                            <div className="transcript-display">
                                {transcript.map((t, i) => (
                                    <span key={i} className={t.isFinal ? 'final' : 'partial'}>
                                        {t.text}{' '}
                                    </span>
                                ))}
                                {transcript.length === 0 && (
                                    <span className="placeholder">Your transcript will appear here...</span>
                                )}
                            </div>
                        </div> */}

                        <div className="interview-controls">
                            {status === 'answering' && (
                                <p className="submit-note">
                                    ⚠️ When you finish answering, please press the Submit button
                                    <br />
                                    {selectedLanguage === 'tamil' && '⚠️ உங்கள் பதில் முடித்தவுடன், Submit பொத்தானை அழுத்தவும்'}
                                    {selectedLanguage === 'hindi' && '⚠️ जब आप उत्तर देना समाप्त कर लें, तो कृपया सबमिट बटन दबाएं'}
                                    {selectedLanguage === 'telugu' && '⚠️ మీరు సమాధానం ఇవ్వడం ముగించినప్పుడు, దయచేసి సబ్మిట్ బటన్‌ను నొక్కండి'}
                                    {selectedLanguage === 'kannada' && '⚠️ ನೀವು ಉತ್ತರಿಸುವುದನ್ನು ಮುಗಿಸಿದಾಗ, ದಯವಿಟ್ಟು ಸಲ್ಲಿಸು ಬಟನ್ ಒತ್ತಿರಿ'}
                                    {selectedLanguage === 'marathi' && '⚠️ जेव्हा तुम्ही उत्तर देणे पूर्ण कराल, कृपया सबमिट बटण दाबा'}
                                    {selectedLanguage === 'bengali' && '⚠️ আপনি উত্তর দেওয়া শেষ করলে, অনুগ্রহ করে সাবমিট বোতামে চাপ দিন।'}
                                    {selectedLanguage === 'malayalam' && '⚠️ നിങ്ങൾ ഉത്തരം നൽകുന്നത് പൂർത്തിയാക്കിയ ശേഷം, ദയവായി സബ്മിറ്റ് ബട്ടൺ അമർത്തുക'}
                                    {selectedLanguage === 'gujarati' && '⚠️ જ્યારે તમે જવાબ આપવાનું સમાપ્ત કરો, ત્યારે કૃપા કરીને સબમિટ બટન દબાવો'}
                                </p>
                            )}
                            <div>
                                <button className="btn btn-outline" onClick={handleStopInterview}>Stop</button>
                                {status === 'answering' && (
                                    <button className="btn btn-primary" onClick={stopRecording}>
                                        Submit
                                    </button>
                                )}
                            </div>
                        </div>
                    </div>

                    <div className="interview-sidebar">
                        <div className="video-feed">
                            <video ref={videoRef} autoPlay muted playsInline className="interview-video" />
                            <div className="video-label">You</div>
                        </div>

                        {/* Microphone Visualizer */}
                        <MicVisualizer 
                            stream={streamRef.current} 
                            isRecording={status === 'answering'}
                        />

                        <div className="proctoring-panel">
                            <h3>Proctoring Status</h3>
                            <div className="proctor-indicators">
                                <div className="proctor-item">
                                    <Eye size={16} />
                                    <span>Face Detection</span>
                                    <span className={`indicator-dot ${proctorStatus.faceDetected ? 'active' : ''}`}></span>
                                </div>
                                <div className="proctor-item">
                                    <Users size={16} />
                                    <span>Eye Tracking</span>
                                    <span className={`indicator-dot ${proctorStatus.eyeTracking ? 'active' : ''}`}></span>
                                </div>
                                <div className="proctor-item">
                                    <Smartphone size={16} />
                                    <span>Device Check</span>
                                    <span className={`indicator-dot ${proctorStatus.deviceCheck ? 'active' : ''}`}></span>
                                </div>
                            </div>

                            {alerts.length > 0 && (
                                <div className="recent-alerts">
                                    <h4>Recent Alerts</h4>
                                    {alerts.slice(-3).reverse().map((alert, i) => (
                                        <div key={i} className={`alert-item alert-${alert.severity || 'warning'}`}>
                                            <AlertTriangle size={14} />
                                            <span>{alert.notes}</span>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </div>
                    </div>
                </div>
            )}

            {/* Hidden audio player for TTS */}
            <audio ref={audioRef} style={{ display: 'none' }} />
        </div>
    );
};
export default InterviewPage;

