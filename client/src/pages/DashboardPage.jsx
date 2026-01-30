import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Briefcase, Users, FileText, Eye, RefreshCw, Trash2, Download, FileSpreadsheet, Table, TrendingDown } from 'lucide-react';
import TeamAnalytics from '../components/TeamAnalytics';
import FunnelReportsModal from '../components/FunnelReportsModal';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import { exportToCSV, exportDetailedToCSV } from '../utils/exportUtils';
import './DashboardPage.css';

const DashboardPage = () => {
    const navigate = useNavigate();
    const [metrics, setMetrics] = useState({ totalJobs: 0, totalCandidates: 0, assessments: 0 });
    const [assessments, setAssessments] = useState([]);
    const [loading, setLoading] = useState(true);
    const [recomputingIds, setRecomputingIds] = useState(new Set());
    const [userInfo, setUserInfo] = useState({ name: 'User', role: 'Admin', region: 'All' });
    const [selectedIds, setSelectedIds] = useState(new Set());
    const [viewMode, setViewMode] = useState('table'); // 'table' or 'grid'
    const [showFunnelModal, setShowFunnelModal] = useState(false);

    useEffect(() => {
        console.log('[DashboardPage] useEffect triggered on mount');
        // Don't fetch if we're currently recomputing
        if (recomputingIds.size === 0) {
            fetchDashboardData();
        } else {
            console.log('[DashboardPage] Skipping fetch - recompute in progress');
        }
    }, []);

    const fetchDashboardData = async () => {
        // Don't fetch if we're currently recomputing
        if (recomputingIds.size > 0) {
            console.log('[DashboardPage] fetchDashboardData blocked - recompute in progress');
            return;
        }
        console.log('[DashboardPage] fetchDashboardData called - setting loading to true');
        try {
            // Fetch metrics (now includes user info)
            const metricsRes = await fetch(getApiUrl(`${API_ENDPOINTS.METRICS_OVERVIEW}?range=30d`), {
                credentials: 'include'
            });
            if (metricsRes.ok) {
                const data = await metricsRes.json();
                setMetrics({
                    totalJobs: data.totalJobs || 0,
                    totalCandidates: data.totalCandidates || 0,
                    assessments: data.completedAssessments || 0
                });
                if (data.user) {
                    setUserInfo(data.user);
                }
            }

            // Fetch recent assessments (now filtered by hierarchy)
            const assessRes = await fetch(getApiUrl(`${API_ENDPOINTS.ASSESSMENTS}?page=1&limit=10`), {
                credentials: 'include'
            });
            if (assessRes.ok) {
                const data = await assessRes.json();
                setAssessments(data.items || []);
            }

            setLoading(false);
        } catch (err) {
            console.error('Error fetching dashboard data:', err);
            setLoading(false);
        }
    };

    const getStatusClass = (status) => {
        if (status === 'completed') return 'status-completed';
        if (status === 'feedback_pending') return 'status-pending';
        if (status === 'pending') return 'status-gray';
        return 'status-gray';
    };

    const handleRecompute = async (id) => {
        if (!window.confirm('Recompute this assessment? This will re-evaluate all answers and regenerate feedback.')) return;
        
        console.log('[Dashboard Recompute] Starting recompute for assessment:', id);
        // Add to recomputing set
        setRecomputingIds(prev => new Set(prev).add(id));
        
        try {
            const response = await fetch(getApiUrl(API_ENDPOINTS.ASSESSMENT_RECOMPUTE(id)), { 
                method: 'POST',
                credentials: 'include'
            });
            
            if (response.ok) {
                const data = await response.json();
                console.log('[Dashboard Recompute] Success, received data:', data);
                
                // Update only the specific assessment in the list
                if (data.assessment) {
                    console.log('[Dashboard Recompute] Updating assessment in list');
                    setAssessments(prevAssessments => 
                        prevAssessments.map(assessment => 
                            assessment.id === id 
                                ? {
                                    ...assessment,
                                    score: data.assessment.total_score,
                                    status: data.assessment.status,
                                    candidate: {
                                        ...assessment.candidate,
                                        name: data.assessment.candidate_name,
                                        email: data.assessment.candidate_email
                                    },
                                    jobTitle: data.assessment.job_title
                                }
                                : assessment
                        )
                    );
                    console.log(`✓ Assessment recomputed successfully! New Score: ${data.overall_score_percent.toFixed(1)}%`);
                } else {
                    console.warn('[Dashboard Recompute] No assessment data in response');
                }
            } else {
                console.error('Failed to recompute assessment');
            }
        } catch (err) {
            console.error('Recompute error:', err);
            alert('Error recomputing assessment');
        } finally {
            console.log('[Dashboard Recompute] Cleaning up, removing from recomputingIds');
            // Remove from recomputing set
            setRecomputingIds(prev => {
                const newSet = new Set(prev);
                newSet.delete(id);
                return newSet;
            });
        }
    };

    const handleDelete = async (id) => {
        if (!window.confirm('Delete this assessment? This will permanently remove all interview data, questions, answers, and transcripts.')) return;
        
        try {
            const response = await fetch(getApiUrl(API_ENDPOINTS.ASSESSMENT_BY_ID(id)), { 
                method: 'DELETE',
                credentials: 'include'
            });
            
            if (response.ok) {
                alert('Assessment deleted successfully');
                fetchDashboardData(); // Refresh the list
            } else {
                alert('Failed to delete assessment');
            }
        } catch (err) {
            console.error('Delete error:', err);
            alert('Error deleting assessment');
        }
    };

    const toggleSelectAll = () => {
        if (selectedIds.size === assessments.length) {
            setSelectedIds(new Set());
        } else {
            setSelectedIds(new Set(assessments.map(a => a.id)));
        }
    };

    const toggleSelect = (id) => {
        const newSelected = new Set(selectedIds);
        if (newSelected.has(id)) {
            newSelected.delete(id);
        } else {
            newSelected.add(id);
        }
        setSelectedIds(newSelected);
    };

    const handleExportCSV = async () => {
        if (selectedIds.size === 0) {
            alert('Please select at least one assessment to export');
            return;
        }

        // Fetch detailed data for selected assessments
        const selectedAssessments = assessments.filter(a => selectedIds.has(a.id));
        
        // Fetch full details for each selected assessment
        const detailedAssessments = await Promise.all(
            selectedAssessments.map(async (assessment) => {
                try {
                    const res = await fetch(getApiUrl(API_ENDPOINTS.ASSESSMENT_BY_ID(assessment.id)), {
                        credentials: 'include'
                    });
                    if (res.ok) {
                        return await res.json();
                    }
                    return assessment;
                } catch (err) {
                    console.error('Error fetching assessment details:', err);
                    return assessment;
                }
            })
        );

        exportDetailedToCSV(detailedAssessments);
    };

    const handleExportSummaryCSV = () => {
        if (selectedIds.size === 0) {
            alert('Please select at least one assessment to export');
            return;
        }

        const selectedAssessments = assessments.filter(a => selectedIds.has(a.id));
        exportToCSV(selectedAssessments);
    };

    return (
        <div className="dashboard-page">
            <div className="page-header">
                <div>
                    <h1>{userInfo.role} Dashboard</h1>
                    <p className="page-subtitle">Welcome back, {userInfo.name}! Here's your recruitment overview for {userInfo.region}.</p>
                </div>
            </div>

            {/* KPI Cards */}
            <div className="kpi-row">
                <div className="kpi-card">
                    <div className="kpi-icon" style={{ background: '#5B6FED' }}>
                        <Briefcase size={24} color="white" />
                    </div>
                    <div className="kpi-content">
                        <p className="kpi-label">TOTAL JOBS</p>
                        <h2 className="kpi-value">{metrics.totalJobs}</h2>
                    </div>
                </div>

                <div className="kpi-card">
                    <div className="kpi-icon" style={{ background: '#EC4899' }}>
                        <Users size={24} color="white" />
                    </div>
                    <div className="kpi-content">
                        <p className="kpi-label">TOTAL CANDIDATES</p>
                        <h2 className="kpi-value">{metrics.totalCandidates}</h2>
                    </div>
                </div>

                <div className="kpi-card">
                    <div className="kpi-icon" style={{ background: '#06B6D4' }}>
                        <FileText size={24} color="white" />
                    </div>
                    <div className="kpi-content">
                        <p className="kpi-label">ASSESSMENTS</p>
                        <h2 className="kpi-value">{metrics.assessments}</h2>
                    </div>
                </div>
            </div>

            {/* Assessment Leaderboard */}
            <div className="content-section">
                <div className="section-header">
                    <h2>Assessment Leaderboard</h2>
                    <div className="header-actions">
                        <button 
                            className="btn-funnel-reports"
                            onClick={() => setShowFunnelModal(true)}
                            title="Funnel Reports"
                        >
                            <TrendingDown size={18} />
                            Funnel Reports
                        </button>
                        {selectedIds.size > 0 && (
                            <div className="export-buttons">
                                <span className="selected-count">{selectedIds.size} selected</span>
                                <button 
                                    className="btn-export btn-summary"
                                    onClick={handleExportSummaryCSV}
                                    title="Export summary as CSV"
                                >
                                    <FileSpreadsheet size={16} />
                                    Summary CSV
                                </button>
                                <button 
                                    className="btn-export btn-detailed"
                                    onClick={handleExportCSV}
                                    title="Export detailed report with answers"
                                >
                                    <Download size={16} />
                                    Detailed CSV
                                </button>
                            </div>
                        )}
                        <button 
                            className="btn-view-toggle"
                            onClick={() => setViewMode(viewMode === 'table' ? 'grid' : 'table')}
                            title={viewMode === 'table' ? 'Switch to grid view' : 'Switch to table view'}
                        >
                            <Table size={16} />
                            {viewMode === 'table' ? 'Grid View' : 'Table View'}
                        </button>
                    </div>
                </div>

                <div className="assessment-table-container">
                    {loading ? (
                        <div className="loading-state">Loading...</div>
                    ) : (
                        <table className="assessment-table">
                            <thead>
                                <tr>
                                    <th className="checkbox-col">
                                        <input
                                            type="checkbox"
                                            checked={selectedIds.size === assessments.length && assessments.length > 0}
                                            onChange={toggleSelectAll}
                                            className="checkbox-input"
                                        />
                                    </th>
                                    <th>ASSESSMENT</th>
                                    <th>CANDIDATE</th>
                                    <th>JOB</th>
                                    <th>SCORE</th>
                                    <th>STATUS</th>
                                    <th>ACTIONS</th>
                                </tr>
                            </thead>
                            <tbody>
                                {assessments.map((assessment) => (
                                    <tr key={assessment.id} className={selectedIds.has(assessment.id) ? 'selected-row' : ''}>
                                        <td className="checkbox-col">
                                            <input
                                                type="checkbox"
                                                checked={selectedIds.has(assessment.id)}
                                                onChange={() => toggleSelect(assessment.id)}
                                                className="checkbox-input"
                                            />
                                        </td>
                                        <td>#{assessment.id}</td>
                                        <td>{assessment.candidate?.name || 'Unknown'}</td>
                                        <td>{assessment.jobTitle || 'N/A'}</td>
                                        <td>
                                            <strong>{(assessment.score || 0.0).toFixed(1)}</strong>/{(assessment.maxScore || 5.0).toFixed(1)}
                                        </td>
                                        <td>
                                            <span className={`status-badge ${getStatusClass(assessment.status)}`}>
                                                {assessment.status || 'pending'}
                                            </span>
                                        </td>
                                        <td>
                                            <div className="action-buttons">
                                                <button
                                                    className="btn-action btn-primary"
                                                    onClick={() => navigate(`/dashboard/assessments/${assessment.id}/report`)}
                                                >
                                                    <FileText size={14} />
                                                    Report
                                                </button>
                                                <button className="btn-action btn-secondary">
                                                    <Eye size={14} />
                                                    Transcripts
                                                </button>
                                                <button
                                                    className="btn-action btn-warning"
                                                    onClick={() => handleRecompute(assessment.id)}
                                                    disabled={recomputingIds.has(assessment.id)}
                                                >
                                                    <RefreshCw size={14} className={recomputingIds.has(assessment.id) ? 'spinning' : ''} />
                                                    {recomputingIds.has(assessment.id) ? 'Computing...' : 'Recompute'}
                                                </button>
                                                <button
                                                    className="btn-action btn-danger"
                                                    onClick={() => handleDelete(assessment.id)}
                                                >
                                                    <Trash2 size={14} />
                                                    Delete
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    )}
                </div>
            </div>

            {/* Team Analytics Section */}
            <div className="content-section">
                <div className="section-header">
                    <h2>Team Performance & Analytics</h2>
                </div>
                <TeamAnalytics />
            </div>
            
            {/* Funnel Reports Modal */}
            <FunnelReportsModal 
                isOpen={showFunnelModal} 
                onClose={() => setShowFunnelModal(false)} 
            />
        </div>
    );
};

export default DashboardPage;
