import React, { useEffect, useRef, useState } from 'react';
import './MicVisualizer.css';
import { Mic, Activity } from 'lucide-react';

const MicVisualizer = ({ stream, isRecording }) => {
    const canvasRef = useRef(null);
    const animationRef = useRef(null);
    const analyserRef = useRef(null);
    const audioContextRef = useRef(null);
    const [volume, setVolume] = useState(0);
    const smoothingRef = useRef(0);

    useEffect(() => {
        if (!stream || !isRecording) {
            if (animationRef.current) {
                cancelAnimationFrame(animationRef.current);
                animationRef.current = null;
            }
            if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
                audioContextRef.current.close();
                audioContextRef.current = null;
            }
            setVolume(0);
            smoothingRef.current = 0;
            return;
        }

        const audioContext = new (window.AudioContext || window.webkitAudioContext)();
        audioContextRef.current = audioContext;
        
        const analyser = audioContext.createAnalyser();
        analyser.fftSize = 2048;
        analyser.smoothingTimeConstant = 0.8;
        analyserRef.current = analyser;

        const source = audioContext.createMediaStreamSource(stream);
        source.connect(analyser);

        const bufferLength = analyser.frequencyBinCount;
        const dataArray = new Uint8Array(bufferLength);
        const timeDomainArray = new Uint8Array(analyser.fftSize);

        const canvas = canvasRef.current;
        const ctx = canvas.getContext('2d');
        const width = canvas.width;
        const height = canvas.height;

        const visualize = () => {
            animationRef.current = requestAnimationFrame(visualize);

            analyser.getByteFrequencyData(dataArray);
            analyser.getByteTimeDomainData(timeDomainArray);

            // Calculate RMS for accurate volume
            let sumSquares = 0;
            for (let i = 0; i < timeDomainArray.length; i++) {
                const normalized = (timeDomainArray[i] - 128) / 128;
                sumSquares += normalized * normalized;
            }
            const rms = Math.sqrt(sumSquares / timeDomainArray.length);
            const currentVolume = Math.min(rms * 4, 1); // Increased sensitivity

            // Much faster response - updates within 0.5s
            if (currentVolume > 0.05) {
                // When speaking - instant rise
                smoothingRef.current = currentVolume;
            } else {
                // When silent - fast decay (reaches 0 in ~0.5s)
                smoothingRef.current = smoothingRef.current * 0.7;
                // Force to 0 if very low
                if (smoothingRef.current < 0.01) {
                    smoothingRef.current = 0;
                }
            }
            
            const smoothVolume = smoothingRef.current;
            
            setVolume(smoothVolume);

            // Clear canvas
            ctx.clearRect(0, 0, width, height);

            // Draw horizontal waveform bars
            const barCount = 60;
            const barWidth = (width / barCount) * 0.7;
            const gap = (width / barCount) * 0.3;

            for (let i = 0; i < barCount; i++) {
                const dataIndex = Math.floor((i / barCount) * bufferLength);
                const value = dataArray[dataIndex] / 255;
                const barHeight = value * height * 0.8 * (0.3 + smoothVolume * 0.7);
                
                const x = i * (barWidth + gap);
                const y = (height - barHeight) / 2;

                // Gradient color based on position and value
                let color;
                const position = i / barCount;
                if (position < 0.33) {
                    color = `rgba(233, 30, 99, ${0.3 + value * 0.7})`;
                } else if (position < 0.66) {
                    color = `rgba(194, 24, 91, ${0.3 + value * 0.7})`;
                } else {
                    color = `rgba(40, 167, 69, ${0.3 + value * 0.7})`;
                }

                ctx.fillStyle = color;
                ctx.fillRect(x, y, barWidth, barHeight);
            }
        };

        visualize();

        return () => {
            if (animationRef.current) {
                cancelAnimationFrame(animationRef.current);
            }
            if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
                audioContextRef.current.close();
            }
        };
    }, [stream, isRecording]);

    const getVolumeStatus = () => {
        if (volume < 0.1) return { text: 'Too quiet', color: '#dc3545', icon: '🔇' };
        if (volume < 0.3) return { text: 'Speak louder', color: '#ffc107', icon: '🔉' };
        if (volume < 0.6) return { text: 'Good level', color: '#28a745', icon: '🔊' };
        return { text: 'Excellent', color: '#e91e63', icon: '🔊' };
    };

    const status = getVolumeStatus();

    return (
        <div className="mic-visualizer-wrapper">
            <div className="visualizer-top-bar">
                <div className="recording-status">
                    <div className="rec-dot"></div>
                    <Mic size={16} />
                    <span>RECORDING</span>
                </div>
                <div className="volume-status" style={{ color: status.color }}>
                    <Activity size={16} />
                    <span>{status.text}</span>
                </div>
            </div>

            <div className="visualizer-main">
                <canvas 
                    ref={canvasRef} 
                    width="600" 
                    height="80"
                    className="waveform-canvas"
                />
            </div>

            <div className="visualizer-bottom-bar">
                <div className="volume-indicator">
                    <span className="indicator-label">Input Level</span>
                    <div className="volume-bar-container">
                        <div 
                            className="volume-bar-fill" 
                            style={{ 
                                width: `${volume * 100}%`,
                                backgroundColor: status.color
                            }}
                        />
                    </div>
                    <span className="indicator-value">{Math.round(volume * 100)}%</span>
                </div>
            </div>
        </div>
    );
};

export default MicVisualizer;

