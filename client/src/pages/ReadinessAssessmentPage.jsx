import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { CheckCircle, AlertCircle } from 'lucide-react';
import { getApiUrl } from '../config/api';
import './ReadinessAssessmentPage.css';

const ReadinessAssessmentPage = () => {
    const navigate = useNavigate();
    const location = useLocation();
    const { interviewId, candidateName } = location.state || {};
    
    // Token validation
    const [validatingToken, setValidatingToken] = useState(!interviewId); // Only validate if no interviewId
    const [tokenValid, setTokenValid] = useState(!!interviewId); // Valid if interviewId exists
    const [tokenData, setTokenData] = useState(null);
    const [tokenError, setTokenError] = useState(null);

    const [responses, setResponses] = useState({
        travelWillingness: null,
        onsiteWillingness: null,
        adaptability: null,
        upskillingWillingness: null,
        workLifeBalance: null
    });

    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState(null);

    // Validate token on mount (only if coming from invite link, not from interview)
    useEffect(() => {
        // If we have interviewId from interview completion, skip token validation
        if (interviewId) {
            console.log('✅ Coming from interview completion, interviewId:', interviewId);
            setValidatingToken(false);
            setTokenValid(true);
            return;
        }
        
        const validateToken = async () => {
            const params = new URLSearchParams(window.location.search);
            const token = params.get('token');
            
            if (!token) {
                setTokenError('Invalid or missing invite link');
                setValidatingToken(false);
                return;
            }
            
            try {
                const response = await fetch(getApiUrl(`/api/candidates/validate-invite/${token}`));
                
                if (response.ok) {
                    const data = await response.json();
                    
                    if (!data.can_take_assessment) {
                        setTokenError(data.message);
                        setTokenValid(false);
                    } else {
                        setTokenData(data);
                        setTokenValid(true);
                    }
                } else {
                    setTokenError('Invalid or expired invite link');
                    setTokenValid(false);
                }
            } catch (err) {
                console.error('Error validating token:', err);
                setTokenError('Failed to validate invite link');
                setTokenValid(false);
            } finally {
                setValidatingToken(false);
            }
        };
        
        validateToken();
    }, [interviewId]);

    const questions = [
        {
            id: 'travelWillingness',
            text: 'Willingness to travel to the office daily despite long commute distance',
            required: true
        },
        {
            id: 'onsiteWillingness',
            text: 'Willingness to work in a fully onsite model',
            required: true
        },
        {
            id: 'adaptability',
            text: 'Adaptability to evolving project requirements',
            required: true
        },
        {
            id: 'upskillingWillingness',
            text: 'Willingness to invest time in upskilling for the role',
            required: true
        },
        {
            id: 'workLifeBalance',
            text: 'Ability to manage work–life balance without impacting performance',
            required: true
        }
    ];

    const handleResponseChange = (questionId, value) => {
        setResponses(prev => ({
            ...prev,
            [questionId]: value
        }));
        setError(null);
    };

    const handleSubmit = async (e) => {
        e.preventDefault();

        // Validate all questions are answered
        const unanswered = questions.filter(q => responses[q.id] === null);
        if (unanswered.length > 0) {
            setError('Please answer all questions before submitting.');
            return;
        }

        setSubmitting(true);
        setError(null);

        try {
            let response;
            
            // If we have interviewId (from interview completion), use that endpoint
            if (interviewId) {
                console.log('📤 Submitting readiness assessment for interview:', interviewId);
                response = await fetch(getApiUrl(`/api/interviews/${interviewId}/readiness-assessment`), {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({
                        responses: responses,
                        submitted_at: new Date().toISOString()
                    })
                });
            } else {
                // Otherwise use token-based submission
                const params = new URLSearchParams(window.location.search);
                const token = params.get('token');
                
                console.log('📤 Submitting readiness assessment with token');
                response = await fetch(getApiUrl(`/api/candidates/submit-readiness-assessment`), {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({
                        token: token,
                        responses: responses,
                        submitted_at: new Date().toISOString()
                    })
                });
            }

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.detail || 'Failed to submit readiness assessment');
            }

            const data = await response.json();
            console.log('✅ Readiness assessment submitted:', data);

            // Navigate to completion page
            navigate('/assessment-complete', {
                state: { 
                    interviewId: interviewId,
                    candidateName: candidateName || tokenData?.candidate_name,
                    message: 'Thank you for completing the readiness assessment!'
                }
            });
        } catch (err) {
            console.error('Error submitting readiness assessment:', err);
            setError(err.message || 'Failed to submit assessment. Please try again.');
            setSubmitting(false);
        }
    };

    // Show loading state while validating token
    if (validatingToken) {
        return (
            <div className="readiness-assessment-container">
                <div className="readiness-assessment-card">
                    <div className="assessment-header">
                        <h1>Validating Invite...</h1>
                        <p className="subtitle">Please wait while we verify your invite link.</p>
                    </div>
                </div>
            </div>
        );
    }

    // Show error if token is invalid
    if (!tokenValid) {
        return (
            <div className="readiness-assessment-container">
                <div className="readiness-assessment-card">
                    <div className="assessment-header">
                        <h1>Invalid Invite</h1>
                        <div className="error-message">
                            <AlertCircle size={18} />
                            <span>{tokenError || 'This invite link is invalid or has expired.'}</span>
                        </div>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="readiness-assessment-container">
            <div className="readiness-assessment-card">
                <div className="assessment-header">
                    <h1>Practical Readiness Assessment</h1>
                    <p className="subtitle">
                        Welcome{candidateName || tokenData?.candidate_name ? `, ${candidateName || tokenData?.candidate_name}` : ''}! Please answer the following questions to help us understand your practical readiness, 
                        flexibility, and alignment with role expectations.
                    </p>
                </div>

                {error && (
                    <div className="error-message">
                        <AlertCircle size={18} />
                        <span>{error}</span>
                    </div>
                )}

                <form onSubmit={handleSubmit} className="readiness-form">
                    <div className="questions-list">
                        {questions.map((question, index) => (
                            <div key={question.id} className="question-item">
                                <div className="question-header">
                                    <span className="question-number">{index + 1}</span>
                                    <h3 className="question-text">{question.text}</h3>
                                </div>
                                <div className="response-options">
                                    <label className={`response-option ${responses[question.id] === 'agree' ? 'selected' : ''}`}>
                                        <input
                                            type="radio"
                                            name={question.id}
                                            value="agree"
                                            checked={responses[question.id] === 'agree'}
                                            onChange={() => handleResponseChange(question.id, 'agree')}
                                            required={question.required}
                                        />
                                        <span className="option-label">
                                            <CheckCircle size={18} />
                                            Agree
                                        </span>
                                    </label>
                                    <label className={`response-option ${responses[question.id] === 'disagree' ? 'selected' : ''}`}>
                                        <input
                                            type="radio"
                                            name={question.id}
                                            value="disagree"
                                            checked={responses[question.id] === 'disagree'}
                                            onChange={() => handleResponseChange(question.id, 'disagree')}
                                            required={question.required}
                                        />
                                        <span className="option-label">
                                            <AlertCircle size={18} />
                                            Disagree
                                        </span>
                                    </label>
                                </div>
                            </div>
                        ))}
                    </div>

                    <div className="form-actions">
                        <button
                            type="submit"
                            className="btn-submit"
                            disabled={submitting}
                        >
                            {submitting ? 'Submitting...' : 'Submit Assessment'}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
};

export default ReadinessAssessmentPage;

