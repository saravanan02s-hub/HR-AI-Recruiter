import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, User, Mail, Phone, MapPin, Calendar, Star, TrendingUp, AlertTriangle, FileText, Award, Target, CheckCircle, XCircle, Briefcase, GraduationCap, Zap, ClipboardCheck, Clock } from 'lucide-react';
import { getApiUrl } from '../config/api';
import './CandidateInfoPage.css';

const CandidateInfoPage = () => {
    const { candidateId } = useParams();
    const navigate = useNavigate();
    const [candidate, setCandidate] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [updating, setUpdating] = useState(false);

    useEffect(() => {
        fetchCandidateInfo();
    }, [candidateId]);

    const fetchCandidateInfo = async () => {
        try {
            setLoading(true);
            const response = await fetch(getApiUrl(`/api/candidates/${candidateId}/info`), {
                credentials: 'include'
            });
            
            if (!response.ok) {
                throw new Error('Failed to fetch candidate information');
            }
            
            const data = await response.json();
            setCandidate(data);
        } catch (err) {
            console.error('Error fetching candidate info:', err);
            setError(err.message);
        } finally {
            setLoading(false);
        }
    };

    const updateCandidateStatus = async (newStatus) => {
        try {
            setUpdating(true);
            const response = await fetch(getApiUrl(`/api/candidates/${candidateId}/status`), {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json'
                },
                credentials: 'include',
                body: JSON.stringify({ status: newStatus })
            });
            
            if (!response.ok) {
                throw new Error('Failed to update candidate status');
            }
            
            await fetchCandidateInfo();
        } catch (err) {
            console.error('Error updating status:', err);
            alert('Failed to update candidate status');
        } finally {
            setUpdating(false);
        }
    };

    const getStatusBadge = (status) => {
        const statusConfig = {
            'applied': { color: '#3B82F6', bg: '#EFF6FF', label: 'Applied' },
            'screening': { color: '#F59E0B', bg: '#FFFBEB', label: 'Screening' },
            'interviewed': { color: '#8B5CF6', bg: '#F3E8FF', label: 'Interviewed' },
            'selected': { color: '#10B981', bg: '#ECFDF5', label: 'Selected' },
            'rejected': { color: '#EF4444', bg: '#FEF2F2', label: 'Rejected' },
            'on_hold': { color: '#6B7280', bg: '#F9FAFB', label: 'On Hold' },
            'qualified': { color: '#10B981', bg: '#ECFDF5', label: 'Qualified' },
            'pending': { color: '#F59E0B', bg: '#FFFBEB', label: 'Pending' }
        };
        
        const config = statusConfig[status] || statusConfig['applied'];
        
        return (
            <span 
                className="status-badge"
                style={{ 
                    color: config.color, 
                    backgroundColor: config.bg,
                    border: `1px solid ${config.color}20`
                }}
            >
                {config.label}
            </span>
        );
    };

    const getScoreColor = (score) => {
        if (score >= 70) return '#10B981';
        if (score >= 50) return '#F59E0B';
        return '#EF4444';
    };

    const getScoreLabel = (score) => {
        if (score >= 85) return 'Exceptional';
        if (score >= 70) return 'Strong Match';
        if (score >= 55) return 'Good Fit';
        if (score >= 40) return 'Moderate';
        if (score >= 25) return 'Weak Match';
        return 'Poor Match';
    };

    if (loading) {
        return (
            <div className="candidate-info-container">
                <div className="loading-state">
                    <div className="spinner"></div>
                    <p>Loading candidate information...</p>
                </div>
            </div>
        );
    }

    if (error) {
        return (
            <div className="candidate-info-container">
                <div className="error-state">
                    <AlertTriangle size={48} color="#EF4444" />
                    <h2>Error Loading Candidate</h2>
                    <p>{error}</p>
                    <button onClick={() => navigate('/dashboard/candidates')} className="btn btn-primary">
                        Back to Candidates
                    </button>
                </div>
            </div>
        );
    }

    if (!candidate) {
        return (
            <div className="candidate-info-container">
                <div className="error-state">
                    <User size={48} color="#6B7280" />
                    <h2>Candidate Not Found</h2>
                    <p>The requested candidate could not be found.</p>
                    <button onClick={() => navigate('/dashboard/candidates')} className="btn btn-primary">
                        Back to Candidates
                    </button>
                </div>
            </div>
        );
    }

    // Extract score breakdown data
    const scoreBreakdown = candidate.score_breakdown || {};
    const extractionDetails = candidate.extraction_details || {};
    const readinessAssessment = candidate.readiness_assessment || null;

    // Readiness assessment questions mapping
    const readinessQuestions = [
        { id: 'travel_willingness', label: 'Willingness to travel to office daily despite long commute' },
        { id: 'onsite_willingness', label: 'Willingness to work in a fully onsite model' },
        { id: 'adaptability', label: 'Adaptability to evolving project requirements' },
        { id: 'upskilling_willingness', label: 'Willingness to invest time in upskilling for the role' },
        { id: 'work_life_balance', label: 'Ability to manage work-life balance without impacting performance' }
    ];

    return (
        <div className="candidate-info-container">
            <div className="candidate-info-header">
                <button onClick={() => navigate('/dashboard/candidates')} className="back-button">
                    <ArrowLeft size={20} />
                    Back to Candidates
                </button>
                <h1>Candidate Information</h1>
            </div>

            <div className="candidate-info-content">
                {/* Basic Information Card */}
                <div className="info-card basic-info">
                    <div className="card-header">
                        <h2><User size={20} /> Basic Information</h2>
                        <div className="status-section">
                            {getStatusBadge(candidate.status)}
                            <select 
                                value={candidate.status} 
                                onChange={(e) => updateCandidateStatus(e.target.value)}
                                disabled={updating}
                                className="status-select"
                            >
                                <option value="applied">Applied</option>
                                <option value="screening">Screening</option>
                                <option value="interviewed">Interviewed</option>
                                <option value="selected">Selected</option>
                                <option value="rejected">Rejected</option>
                                <option value="on_hold">On Hold</option>
                            </select>
                        </div>
                    </div>
                    <div className="basic-details">
                        <div className="detail-item">
                            <User size={16} />
                            <span className="label">Name:</span>
                            <span className="value">{candidate.name}</span>
                        </div>
                        <div className="detail-item">
                            <Mail size={16} />
                            <span className="label">Email:</span>
                            <span className="value">{candidate.email}</span>
                        </div>
                        <div className="detail-item">
                            <Phone size={16} />
                            <span className="label">Phone:</span>
                            <span className="value">{candidate.phone || 'Not provided'}</span>
                        </div>
                        <div className="detail-item">
                            <MapPin size={16} />
                            <span className="label">Location:</span>
                            <span className="value">{candidate.location || 'Not provided'}</span>
                        </div>
                        <div className="detail-item">
                            <Calendar size={16} />
                            <span className="label">Applied:</span>
                            <span className="value">{new Date(candidate.created_at).toLocaleDateString()}</span>
                        </div>
                        <div className="detail-item">
                            <FileText size={16} />
                            <span className="label">Job Applied:</span>
                            <span className="value">{candidate.job_title || 'Not specified'}</span>
                        </div>
                    </div>
                </div>

                {/* ATS Score and Readiness Assessment Row */}
                <div className="info-card score-card">
                    <div className="card-header">
                        <h2><Star size={20} /> ATS Score</h2>
                        <span className="score-label-badge" style={{ color: getScoreColor(candidate.ats_score || 0) }}>
                            {scoreBreakdown.total?.is_fresher_bypass 
                                ? (scoreBreakdown.total?.bypass_type === 'career_switcher' ? '🔄 Career Switcher' : '🎓 Fresher')
                                : getScoreLabel(candidate.ats_score || 0)}
                        </span>
                    </div>
                    <div className="score-content">
                        <div className="score-circle-container">
                            <div className="score-circle" style={{ borderColor: getScoreColor(candidate.ats_score || 0) }}>
                                <div 
                                    className="score-value"
                                    style={{ color: getScoreColor(candidate.ats_score || 0) }}
                                >
                                    {candidate.ats_score || 0}
                                </div>
                                <div className="score-label">out of 100</div>
                            </div>
                        </div>
                        
                        {/* Detailed Score Breakdown */}
                        <div className="score-breakdown-detailed">
                            <h4>Score Breakdown {scoreBreakdown.total?.is_fresher_bypass && (
                                <span className={`fresher-badge ${scoreBreakdown.total?.bypass_type === 'career_switcher' ? 'career-switcher' : ''}`}>
                                    {scoreBreakdown.total?.bypass_type === 'career_switcher' ? 'Career Switcher' : 'Fresher Bypass'}
                                </span>
                            )}</h4>
                            
                            {/* Fresher Bypass Breakdown */}
                            {scoreBreakdown.total?.is_fresher_bypass ? (
                                <>
                                    {/* Fresher Base Score */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <Star size={16} />
                                            <span className="breakdown-label">
                                                {scoreBreakdown.total?.bypass_type === 'career_switcher' ? 'Career Switcher Base' : 'Fresher Base Score'}
                                            </span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.fresher_base?.score || 70}/{scoreBreakdown.fresher_base?.max || 70}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: '100%',
                                                    backgroundColor: '#10B981'
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.total?.bypass_type === 'career_switcher' 
                                                ? `Unrelated experience (${scoreBreakdown.experience?.candidate_years || 0} yrs) - treated as fresher`
                                                : 'Eligible for fresher role'}
                                        </div>
                                    </div>

                                    {/* Qualification Score */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <GraduationCap size={16} />
                                            <span className="breakdown-label">Qualification</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.qualification?.score || 0}/{scoreBreakdown.qualification?.max || 10}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.qualification?.score || 0) / 10) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.qualification?.score || 0) / 10) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.qualification?.match_type || 'Not evaluated'}
                                        </div>
                                    </div>

                                    {/* Languages Score */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <Zap size={16} />
                                            <span className="breakdown-label">Languages</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.languages?.score || 0}/{scoreBreakdown.languages?.max || 10}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.languages?.score || 0) / 10) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.languages?.score || 0) / 10) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.languages?.matched || 0} of {scoreBreakdown.languages?.required || 0} languages matched
                                        </div>
                                    </div>

                                    {/* Extra Skills Score */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <Award size={16} />
                                            <span className="breakdown-label">Extra Skills</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.extra_skills?.score || 0}/{scoreBreakdown.extra_skills?.max || 10}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.extra_skills?.score || 0) / 10) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.extra_skills?.score || 0) / 10) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.extra_skills?.count || 0} additional skills
                                        </div>
                                    </div>
                                </>
                            ) : (
                                <>
                                    {/* Standard Breakdown - Critical Skills */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <Zap size={16} />
                                            <span className="breakdown-label">Critical Skills</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.critical_skills?.score || 0}/{scoreBreakdown.critical_skills?.max || 50}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.critical_skills?.score || 0) / (scoreBreakdown.critical_skills?.max || 50)) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.critical_skills?.score || 0) / (scoreBreakdown.critical_skills?.max || 50)) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.critical_skills?.matched || 0} of {scoreBreakdown.critical_skills?.required || 0} matched
                                        </div>
                                    </div>

                                    {/* Experience */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <Briefcase size={16} />
                                            <span className="breakdown-label">Experience</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.experience?.score || 0}/{scoreBreakdown.experience?.max || 20}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.experience?.score || 0) / (scoreBreakdown.experience?.max || 20)) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.experience?.score || 0) / (scoreBreakdown.experience?.max || 20)) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.experience?.is_fresher_role ? 'Fresher Role' : `${scoreBreakdown.experience?.candidate_years || 0}/${scoreBreakdown.experience?.required_years || 0} years`}
                                            {scoreBreakdown.experience?.evidence && ` • ${scoreBreakdown.experience.evidence}`}
                                        </div>
                                    </div>

                                    {/* Education */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <GraduationCap size={16} />
                                            <span className="breakdown-label">Education</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.education?.score || 0}/{scoreBreakdown.education?.max || 10}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.education?.score || 0) / (scoreBreakdown.education?.max || 10)) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.education?.score || 0) / (scoreBreakdown.education?.max || 10)) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.education?.match_type || 'Not evaluated'}
                                        </div>
                                    </div>

                                    {/* Preferred Skills */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <Award size={16} />
                                            <span className="breakdown-label">Preferred Skills</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.preferred_skills?.score || 0}/{scoreBreakdown.preferred_skills?.max || 10}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.preferred_skills?.score || 0) / (scoreBreakdown.preferred_skills?.max || 10)) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.preferred_skills?.score || 0) / (scoreBreakdown.preferred_skills?.max || 10)) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            {scoreBreakdown.preferred_skills?.matched || 0} matched
                                        </div>
                                    </div>

                                    {/* Work History */}
                                    <div className="breakdown-item">
                                        <div className="breakdown-header">
                                            <FileText size={16} />
                                            <span className="breakdown-label">Work History</span>
                                            <span className="breakdown-score">
                                                {scoreBreakdown.work_history?.score || 0}/{scoreBreakdown.work_history?.max || 10}
                                            </span>
                                        </div>
                                        <div className="breakdown-bar">
                                            <div 
                                                className="breakdown-fill"
                                                style={{ 
                                                    width: `${((scoreBreakdown.work_history?.score || 0) / (scoreBreakdown.work_history?.max || 10)) * 100}%`,
                                                    backgroundColor: getScoreColor(((scoreBreakdown.work_history?.score || 0) / (scoreBreakdown.work_history?.max || 10)) * 100)
                                                }}
                                            ></div>
                                        </div>
                                        <div className="breakdown-detail">
                                            Relevance: {scoreBreakdown.work_history?.relevance || 'none'}
                                        </div>
                                    </div>
                                </>
                            )}
                        </div>
                    </div>
                </div>

                {/* Readiness Assessment Card */}
                <div className="info-card readiness-card">
                    <div className="card-header">
                        <h2><ClipboardCheck size={20} /> Readiness Assessment</h2>
                        {readinessAssessment ? (
                            <span className="assessment-status completed">
                                <CheckCircle size={14} />
                                Completed
                            </span>
                        ) : (
                            <span className="assessment-status pending">
                                <Clock size={14} />
                                Pending
                            </span>
                        )}
                    </div>
                    <div className="readiness-content">
                        {readinessQuestions.map((question, index) => {
                            const response = readinessAssessment ? readinessAssessment[question.id] : null;
                            return (
                                <div key={question.id} className="readiness-item">
                                    <div className="readiness-question">
                                        <span className="question-number">{index + 1}</span>
                                        <span className="question-text">{question.label}</span>
                                    </div>
                                    <div className="readiness-response">
                                        {response ? (
                                            <span className={`response-badge ${response === 'agree' ? 'agree' : 'disagree'}`}>
                                                {response === 'agree' ? (
                                                    <><CheckCircle size={14} /> Agree</>
                                                ) : (
                                                    <><XCircle size={14} /> Disagree</>
                                                )}
                                            </span>
                                        ) : (
                                            <span className="response-badge pending">
                                                <Clock size={14} /> Yet to take assessment
                                            </span>
                                        )}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                </div>

                {/* Skills Analysis Card */}
                {(extractionDetails.critical_skills_matched?.length > 0 || extractionDetails.critical_skills_missing?.length > 0) && (
                    <div className="info-card skills-analysis-card">
                        <div className="card-header">
                            <h2><Zap size={20} /> Skills Analysis</h2>
                        </div>
                        <div className="skills-analysis-content">
                            {/* Matched Skills */}
                            {extractionDetails.critical_skills_matched?.length > 0 && (
                                <div className="skills-section matched-skills">
                                    <h4><CheckCircle size={16} /> Matched Critical Skills</h4>
                                    <div className="skills-tags">
                                        {extractionDetails.critical_skills_matched.map((skill, index) => (
                                            <span key={index} className="skill-tag matched">{skill}</span>
                                        ))}
                                    </div>
                                </div>
                            )}
                            
                            {/* Missing Skills */}
                            {extractionDetails.critical_skills_missing?.length > 0 && (
                                <div className="skills-section missing-skills">
                                    <h4><XCircle size={16} /> Missing Critical Skills</h4>
                                    <div className="skills-tags">
                                        {extractionDetails.critical_skills_missing.map((skill, index) => (
                                            <span key={index} className="skill-tag missing">{skill}</span>
                                        ))}
                                    </div>
                                </div>
                            )}

                            {/* Preferred Skills */}
                            {extractionDetails.preferred_skills_matched?.length > 0 && (
                                <div className="skills-section preferred-skills">
                                    <h4><Award size={16} /> Matched Preferred Skills</h4>
                                    <div className="skills-tags">
                                        {extractionDetails.preferred_skills_matched.map((skill, index) => (
                                            <span key={index} className="skill-tag preferred">{skill}</span>
                                        ))}
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>
                )}

                {/* Evaluation Summary */}
                <div className="info-card summary-card">
                    <div className="card-header">
                        <h2><FileText size={20} /> Evaluation Summary</h2>
                    </div>
                    <div className="summary-content">
                        <p>{candidate.evaluation_summary || 'No evaluation summary available.'}</p>
                    </div>
                </div>

                {/* Strengths */}
                <div className="info-card strengths-card">
                    <div className="card-header">
                        <h2><Award size={20} /> Strengths</h2>
                    </div>
                    <div className="strengths-content">
                        {candidate.strengths && candidate.strengths.length > 0 ? (
                            <ul className="strengths-list">
                                {candidate.strengths.map((strength, index) => (
                                    <li key={index} className="strength-item">
                                        <TrendingUp size={16} />
                                        {strength}
                                    </li>
                                ))}
                            </ul>
                        ) : (
                            <p className="no-data">No strengths identified yet.</p>
                        )}
                    </div>
                </div>

                {/* Areas of Improvement */}
                <div className="info-card improvements-card">
                    <div className="card-header">
                        <h2><Target size={20} /> Areas of Improvement</h2>
                    </div>
                    <div className="improvements-content">
                        {candidate.areas_of_improvement && candidate.areas_of_improvement.length > 0 ? (
                            <ul className="improvements-list">
                                {candidate.areas_of_improvement.map((improvement, index) => (
                                    <li key={index} className="improvement-item">
                                        <AlertTriangle size={16} />
                                        {improvement}
                                    </li>
                                ))}
                            </ul>
                        ) : (
                            <p className="no-data">No areas of improvement identified yet.</p>
                        )}
                    </div>
                </div>
            </div>
        </div>
    );
};

export default CandidateInfoPage;
