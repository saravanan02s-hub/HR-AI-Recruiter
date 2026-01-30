import React, { useState, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { AlertTriangle, XCircle, Eye, Users, Smartphone, Clock } from 'lucide-react';
import { getApiUrl } from '../config/api';
import './AssessmentTerminatedPage.css';

const AssessmentTerminatedPage = () => {
    const location = useLocation();
    const navigate = useNavigate();
    const { interviewId, violations } = location.state || {};
    
    const [violationDetails, setViolationDetails] = useState([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        if (!interviewId) {
            // If no interview ID, redirect to home
            navigate('/');
            return;
        }

        // Fetch violation details from backend
        fetchViolationDetails();
    }, [interviewId]);

    const fetchViolationDetails = async () => {
        try {
            const res = await fetch(getApiUrl(`/api/interviews/${interviewId}/proctor/violations`));
            if (res.ok) {
                const data = await res.json();
                setViolationDetails(data.violations || []);
            }
        } catch (err) {
            console.error('Failed to fetch violation details:', err);
        } finally {
            setLoading(false);
        }
    };

    const getViolationIcon = (type) => {
        switch (type) {
            case 'no_face':
            case 'multi_face':
                return <Eye size={20} />;
            case 'device_detected':
                return <Smartphone size={20} />;
            case 'cursor_left':
            case 'window_blur':
                return <Users size={20} />;
            default:
                return <AlertTriangle size={20} />;
        }
    };

    const getViolationLabel = (type) => {
        const labels = {
            'no_face': 'No Face Detected',
            'multi_face': 'Multiple Faces Detected',
            'device_detected': 'Electronic Device Detected',
            'cursor_left': 'Cursor Left Window',
            'window_blur': 'Window Focus Lost',
            'no_eyes': 'Eyes Not Detected',
            'eyes_partial': 'Eyes Partially Detected'
        };
        return labels[type] || type;
    };

    const formatTimestamp = (timestamp) => {
        const date = new Date(timestamp);
        return date.toLocaleTimeString('en-US', { 
            hour: '2-digit', 
            minute: '2-digit', 
            second: '2-digit' 
        });
    };

    const groupViolationsByType = () => {
        const grouped = {};
        violationDetails.forEach(v => {
            if (!grouped[v.event_type]) {
                grouped[v.event_type] = [];
            }
            grouped[v.event_type].push(v);
        });
        return grouped;
    };

    const groupedViolations = groupViolationsByType();

    return (
        <div className="app-container">
            <header className="app-header">
                <div className="logo">
                    
                    matrimony.com
                </div>
            </header>

            <div className="termination-container">
                <div className="termination-card">
                    <div className="termination-icon">
                        <XCircle size={64} className="error-icon" />
                    </div>

                    <h1 className="termination-title">Interview Terminated</h1>
                    <p className="termination-subtitle">
                        Your interview has been terminated due to multiple proctoring violations.
                    </p>

                    <div className="termination-warning-box">
                        <AlertTriangle size={24} />
                        <div>
                            <strong>Maximum Warnings Exceeded</strong>
                            <p>You received 3 or more critical violations during the interview.</p>
                        </div>
                    </div>

                    {loading ? (
                        <div className="loading-spinner">Loading violation details...</div>
                    ) : (
                        <>
                            <div className="violation-summary">
                                <h2>Violation Summary</h2>
                                <div className="violation-stats">
                                    <div className="stat-item">
                                        <span className="stat-number">{violationDetails.length}</span>
                                        <span className="stat-label">Total Violations</span>
                                    </div>
                                    <div className="stat-item">
                                        <span className="stat-number">{Object.keys(groupedViolations).length}</span>
                                        <span className="stat-label">Violation Types</span>
                                    </div>
                                </div>
                            </div>

                            {Object.keys(groupedViolations).length > 0 && (
                                <div className="violation-details">
                                    <h3>Violation Details</h3>
                                    {Object.entries(groupedViolations).map(([type, violations]) => (
                                        <div key={type} className="violation-type-group">
                                            <div className="violation-type-header">
                                                {getViolationIcon(type)}
                                                <span className="violation-type-label">
                                                    {getViolationLabel(type)}
                                                </span>
                                                <span className="violation-count-badge">
                                                    {violations.length}
                                                </span>
                                            </div>
                                            <div className="violation-instances">
                                                {violations.slice(0, 3).map((v, idx) => (
                                                    <div key={idx} className="violation-instance">
                                                        <Clock size={14} />
                                                        <span>{formatTimestamp(v.timestamp)}</span>
                                                        {v.notes && <span className="violation-notes">- {v.notes}</span>}
                                                    </div>
                                                ))}
                                                {violations.length > 3 && (
                                                    <div className="violation-instance more">
                                                        +{violations.length - 3} more instances
                                                    </div>
                                                )}
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </>
                    )}

                    <div className="termination-actions">
                        <button 
                            className="btn btn-primary"
                            onClick={() => navigate('/')}
                        >
                            Return to Home
                        </button>
                    </div>

                    <div className="termination-footer">
                        <p>
                            If you believe this termination was in error, please contact support 
                            with your interview ID: <strong>{interviewId}</strong>
                        </p>
                    </div>
                </div>
            </div>
        </div>
    );
};

export default AssessmentTerminatedPage;
