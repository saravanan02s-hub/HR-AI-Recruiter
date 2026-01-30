import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileText, Eye, RefreshCw, Trash2, Trophy, Filter, BarChart3, Download, ChevronDown, Search, Info, User } from 'lucide-react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import { exportToCSV, exportDetailedToCSV, exportToPDF, exportMultipleAssessmentsToPDF } from '../utils/exportUtils';
import { useExportManager } from '../hooks/useExportManager';
import ExportProgress from '../components/ExportProgress';
import './AssessmentsPage.css';

const RESUME_THRESHOLD = import.meta.env.VITE_RESUME_THRESHOLD || '50';

const AssessmentsPage = () => {
    const navigate = useNavigate();
    const [assessments, setAssessments] = useState([]);
    const [hrUsers, setHrUsers] = useState([]);
    const [loading, setLoading] = useState(true);
    const [recomputingIds, setRecomputingIds] = useState(new Set());
    const [page, setPage] = useState(1);
    const [total, setTotal] = useState(0);
    const limit = 1000; // Load all for client-side filtering
    
    // Filter and sort states
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedHr, setSelectedHr] = useState('all');
    const [sortBy, setSortBy] = useState('date');
    const [statusFilter, setStatusFilter] = useState('all');
    
    const [viewMode, setViewMode] = useState('table'); // 'table' or 'leaderboard'
    const [filterRegion, setFilterRegion] = useState('all');
    const [filterDepartment, setFilterDepartment] = useState('all');
    const [filterRole, setFilterRole] = useState('all');
    const [selectedIds, setSelectedIds] = useState(new Set());
    const [showExportMenu, setShowExportMenu] = useState(false);
    const exportMenuRef = useRef(null);
    const { exports, addExport, updateExport, completeExport, failExport, removeExport } = useExportManager();

    useEffect(() => {
        console.log('[AssessmentsPage] useEffect triggered, page:', page);
        if (recomputingIds.size === 0) {
            fetchAssessments();
        } else {
            console.log('[AssessmentsPage] Skipping fetch - recompute in progress');
        }
        fetchHrUsers();
    }, []);

    useEffect(() => {
        if (recomputingIds.size === 0) {
            fetchAssessments();
        }
    }, [searchQuery, selectedHr, sortBy, statusFilter]);

    const fetchAssessments = async () => {
        if (recomputingIds.size > 0) {
            console.log('[AssessmentsPage] fetchAssessments blocked - recompute in progress');
            return;
        }
        console.log('[AssessmentsPage] fetchAssessments called - setting loading to true');
        setLoading(true);
        try {
            const params = new URLSearchParams({
                page: '1',
                limit: limit.toString(),
                search: searchQuery,
                hr_filter: selectedHr,
                sort_by: sortBy,
                status: statusFilter
            });
            
            const res = await fetch(getApiUrl(`${API_ENDPOINTS.ASSESSMENTS}?${params}`), {
                credentials: 'include'
            });
            if (res.ok) {
                const data = await res.json();
                setAssessments(data.items || []);
                setTotal(data.total || 0);
            }
        } catch (err) {
            console.error('Error fetching assessments:', err);
        } finally {
            setLoading(false);
        }
    };

    const fetchHrUsers = async () => {
        try {
            const res = await fetch(getApiUrl('/api/hierarchy/accessible-users'), {
                credentials: 'include'
            });
            if (res.ok) {
                const data = await res.json();
                setHrUsers(data || []);
            }
        } catch (err) {
            console.error('Error fetching HR users:', err);
        }
    };

    const getStatusClass = (status) => {
        if (status === 'completed') return 'status-completed';
        if (status === 'in_progress') return 'status-in-progress';
        if (status === 'pending') return 'status-pending';
        return 'status-gray';
    };

    const getStatusBadgeClass = (status) => {
        if (status === 'completed') return 'badge-completed';
        if (status === 'in_progress') return 'badge-in-progress';
        if (status === 'pending') return 'badge-pending';
        return 'badge-gray';
    };

    const handleRecompute = async (id) => {
        if (!window.confirm('Recompute this assessment? This will re-evaluate all answers and regenerate feedback.')) return;
        
        console.log('[Recompute] Starting recompute for assessment:', id);
        setRecomputingIds(prev => new Set(prev).add(id));
        
        try {
            const response = await fetch(getApiUrl(API_ENDPOINTS.ASSESSMENT_RECOMPUTE(id)), { 
                method: 'POST',
                credentials: 'include'
            });
            
            if (response.ok) {
                const data = await response.json();
                console.log('[Recompute] Success, received data:', data);
                
                if (data.assessment) {
                    console.log('[Recompute] Updating assessment in list');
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
                    console.warn('[Recompute] No assessment data in response');
                }
            } else {
                console.error('Failed to recompute assessment');
            }
        } catch (err) {
            console.error('Recompute error:', err);
            alert('Error recomputing assessment');
        } finally {
            console.log('[Recompute] Cleaning up, removing from recomputingIds');
            setRecomputingIds(prev => {
                const newSet = new Set(prev);
                newSet.delete(id);
                return newSet;
            });
        }
    };

    const handleDelete = async (id) => {
        if (!window.confirm('Delete this assessment? This will permanently remove all interview data, questions, answers, and transcripts.')) return;
        
        setLoading(true);
        try {
            const response = await fetch(getApiUrl(API_ENDPOINTS.ASSESSMENT_BY_ID(id)), { 
                method: 'DELETE',
                credentials: 'include'
            });
            
            if (response.ok) {
                alert('Assessment deleted successfully');
                fetchAssessments();
            } else {
                alert('Failed to delete assessment');
            }
        } catch (err) {
            console.error('Delete error:', err);
            alert('Error deleting assessment');
        } finally {
            setLoading(false);
        }
    };

    const formatDate = (dateStr) => {
        if (!dateStr) return 'N/A';
        const date = new Date(dateStr);
        return date.toLocaleString('en-US', {
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit'
        });
    };

    // Get unique values for filters
    const getUniqueRegions = () => {
        const regions = [...new Set(assessments.map(a => a.candidate?.region || 'Not Specified'))];
        return regions.sort();
    };

    const getUniqueDepartments = () => {
        const departments = [...new Set(assessments.map(a => a.jobDepartment || 'Not Specified'))];
        return departments.sort();
    };

    const getUniqueRoles = () => {
        const roles = [...new Set(assessments.map(a => a.jobTitle || 'N/A'))];
        return roles.sort();
    };

    // Filter and sort assessments for leaderboard
    const getLeaderboardData = () => {
        let filtered = assessments.filter(a => a.status === 'completed');

        // Apply filters
        if (filterRegion !== 'all') {
            filtered = filtered.filter(a => (a.candidate?.region || 'Not Specified') === filterRegion);
        }
        if (filterDepartment !== 'all') {
            filtered = filtered.filter(a => (a.jobDepartment || 'Not Specified') === filterDepartment);
        }
        if (filterRole !== 'all') {
            filtered = filtered.filter(a => (a.jobTitle || 'N/A') === filterRole);
        }

        // Sort by selected criteria
        const sorted = [...filtered].sort((a, b) => {
            if (sortBy === 'score') {
                const scorePercentA = (a.score / a.maxScore) * 100;
                const scorePercentB = (b.score / b.maxScore) * 100;
                return scorePercentB - scorePercentA; // Descending
            } else if (sortBy === 'region') {
                return (a.candidate?.region || '').localeCompare(b.candidate?.region || '');
            } else if (sortBy === 'department') {
                return (a.jobDepartment || '').localeCompare(b.jobDepartment || '');
            } else if (sortBy === 'role') {
                return (a.jobTitle || '').localeCompare(b.jobTitle || '');
            }
            return 0;
        });

        return sorted;
    };

    const getScorePercentage = (assessment) => {
        if (!assessment.maxScore || assessment.maxScore === 0) return 0;
        return ((assessment.score / assessment.maxScore) * 100).toFixed(1);
    };

    const getRankBadgeClass = (rank) => {
        if (rank === 1) return 'rank-gold';
        if (rank === 2) return 'rank-silver';
        if (rank === 3) return 'rank-bronze';
        return 'rank-default';
    };

    // Selection handlers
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

    // Export handlers with progress tracking
    const handleExportCSV = async () => {
        if (selectedIds.size === 0) {
            alert('Please select at least one assessment to export');
            return;
        }
        setShowExportMenu(false);

        const exportId = addExport(selectedIds.size, 'CSV');
        
        try {
            const res = await fetch(getApiUrl('/api/assessments/batch'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({ ids: Array.from(selectedIds) })
            });

            if (!res.ok) {
                throw new Error('Failed to fetch assessments');
            }

            const data = await res.json();
            const detailedAssessments = data.assessments || [];

            const filename = await exportDetailedToCSV(detailedAssessments, (progress, eta) => {
                updateExport(exportId, { progress, eta });
            });

            completeExport(exportId, filename);
        } catch (error) {
            failExport(exportId, error.message);
        }
    };

    const handleExportDOCX = async () => {
        if (selectedIds.size === 0) {
            alert('Please select at least one assessment to export');
            return;
        }
        setShowExportMenu(false);
        alert('DOCX export coming soon! For now, please use PDF export.');
    };

    const handleExportPDF = async () => {
        if (selectedIds.size === 0) {
            alert('Please select at least one assessment to export');
            return;
        }
        setShowExportMenu(false);

        const exportId = addExport(selectedIds.size, 'PDF');

        try {
            const res = await fetch(getApiUrl('/api/assessments/batch'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({ ids: Array.from(selectedIds) })
            });

            if (!res.ok) {
                throw new Error('Failed to fetch assessments');
            }

            const data = await res.json();
            const detailedAssessments = data.assessments || [];
            
            if (detailedAssessments.length > 1) {
                const filename = await exportMultipleAssessmentsToPDF(detailedAssessments, (progress, eta) => {
                    updateExport(exportId, { progress, eta });
                });
                
                completeExport(exportId, filename);
            } else if (detailedAssessments.length === 1) {
                const assessment = detailedAssessments[0];
                const filename = await exportToPDF(
                    assessment, 
                    assessment.candidate?.name || 'candidate',
                    (progress, eta) => {
                        updateExport(exportId, { progress, eta });
                    }
                );
                completeExport(exportId, filename);
            }
        } catch (error) {
            failExport(exportId, error.message);
        }
    };

    // Close export menu when clicking outside
    useEffect(() => {
        const handleClickOutside = (event) => {
            if (exportMenuRef.current && !exportMenuRef.current.contains(event.target)) {
                setShowExportMenu(false);
            }
        };

        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    return (
        <div className="assessments-page">
            <ExportProgress exports={exports} onClose={removeExport} />
            
            <div className="page-header">
                <h1>Assessments</h1>
                <div className="header-actions">
                    {selectedIds.size > 0 && (
                        <div className="export-dropdown" ref={exportMenuRef}>
                            <button 
                                className="btn-export-main"
                                onClick={() => setShowExportMenu(!showExportMenu)}
                            >
                                <Download size={18} />
                                Export ({selectedIds.size})
                                <ChevronDown size={16} />
                            </button>
                            {showExportMenu && (
                                <div className="export-menu">
                                    <button className="export-option" onClick={handleExportCSV}>
                                        <FileText size={16} />
                                        Export as CSV
                                    </button>
                                    <button className="export-option" onClick={handleExportDOCX}>
                                        <FileText size={16} />
                                        Export as DOCX
                                    </button>
                                    <button className="export-option" onClick={handleExportPDF}>
                                        <FileText size={16} />
                                        Export as PDF
                                    </button>
                                </div>
                            )}
                        </div>
                    )}
                    <div className="view-toggle">
                        <button 
                            className={`toggle-btn ${viewMode === 'table' ? 'active' : ''}`}
                            onClick={() => setViewMode('table')}
                        >
                            <BarChart3 size={18} />
                            Table View
                        </button>
                        <button 
                            className={`toggle-btn ${viewMode === 'leaderboard' ? 'active' : ''}`}
                            onClick={() => setViewMode('leaderboard')}
                        >
                            <Trophy size={18} />
                            Leaderboard
                        </button>
                    </div>
                </div>
            </div>

            {/* Filters Section */}
            <div className="filters-container">
                <div className="search-box">
                    <Search size={16} className="search-icon" />
                    <input
                        type="text"
                        placeholder="Search by name, email, or score..."
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        className="search-input"
                    />
                </div>
                
                <select 
                    className="filter-select"
                    value={selectedHr}
                    onChange={(e) => setSelectedHr(e.target.value)}
                >
                    <option value="all">All HR Users</option>
                    {hrUsers.map(hr => (
                        <option key={hr.empid} value={hr.empid}>
                            {hr.name} ({hr.role_name})
                        </option>
                    ))}
                </select>
                
                <select 
                    className="filter-select"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                >
                    <option value="all">All Status</option>
                    <option value="completed">Completed</option>
                    <option value="in_progress">In Progress</option>
                    <option value="accepted">Accepted (≥{RESUME_THRESHOLD})</option>
                    <option value="rejected">Rejected (&lt;{RESUME_THRESHOLD})</option>
                </select>
                
                <select 
                    className="filter-select"
                    value={sortBy}
                    onChange={(e) => setSortBy(e.target.value)}
                >
                    <option value="date">Sort by Date</option>
                    <option value="name">Sort by Name</option>
                    <option value="score">Sort by Score</option>
                </select>
            </div>

            {/* Leaderboard View */}
            {viewMode === 'leaderboard' && (
                <div className="leaderboard-section">
                    <div className="leaderboard-controls">
                        <div className="control-group">
                            <label>Filter Region:</label>
                            <select value={filterRegion} onChange={(e) => setFilterRegion(e.target.value)}>
                                <option value="all">All Regions</option>
                                {getUniqueRegions().map(region => (
                                    <option key={region} value={region}>{region}</option>
                                ))}
                            </select>
                        </div>
                        <div className="control-group">
                            <label>Filter Department:</label>
                            <select value={filterDepartment} onChange={(e) => setFilterDepartment(e.target.value)}>
                                <option value="all">All Departments</option>
                                {getUniqueDepartments().map(dept => (
                                    <option key={dept} value={dept}>{dept}</option>
                                ))}
                            </select>
                        </div>
                        <div className="control-group">
                            <label>Filter Role:</label>
                            <select value={filterRole} onChange={(e) => setFilterRole(e.target.value)}>
                                <option value="all">All Roles</option>
                                {getUniqueRoles().map(role => (
                                    <option key={role} value={role}>{role}</option>
                                ))}
                            </select>
                        </div>
                    </div>

                    <div className="leaderboard-container">
                        {loading ? (
                            <div className="loading-state">Loading leaderboard...</div>
                        ) : getLeaderboardData().length === 0 ? (
                            <div className="empty-state">No completed assessments found</div>
                        ) : (
                            <div className="leaderboard-list">
                                {getLeaderboardData().map((assessment, index) => (
                                    <div key={assessment.id} className={`leaderboard-card ${getRankBadgeClass(index + 1)}`}>
                                        <div className="rank-badge">
                                            <span className="rank-number">#{index + 1}</span>
                                            {index < 3 && <Trophy size={20} />}
                                        </div>
                                        <div className="candidate-info">
                                            <h3>{assessment.candidate?.name || 'Unknown'}</h3>
                                            <div className="info-row">
                                                <span className="info-label">Role:</span>
                                                <span className="info-value">{assessment.jobTitle || 'N/A'}</span>
                                            </div>
                                            <div className="info-row">
                                                <span className="info-label">Department:</span>
                                                <span className="info-value">{assessment.jobDepartment || 'Not Specified'}</span>
                                            </div>
                                            <div className="info-row">
                                                <span className="info-label">Region:</span>
                                                <span className="info-value">{assessment.candidate?.region || 'Not Specified'}</span>
                                            </div>
                                            <div className="info-row">
                                                <span className="info-label">Uploaded By:</span>
                                                <span className="info-value">{assessment.uploadedBy || 'Unknown'}</span>
                                            </div>
                                        </div>
                                        <div className="score-display">
                                            <div className="score-circle">
                                                <span className="score-percentage">{getScorePercentage(assessment)}%</span>
                                            </div>
                                            <div className="score-details">
                                                <span className="score-points">{assessment.score?.toFixed(1) || '0.0'} / {assessment.maxScore?.toFixed(1) || '5.0'}</span>
                                                <span className="match-score">Match: {assessment.matchScore?.toFixed(1) || '0'}%</span>
                                            </div>
                                        </div>
                                        <div className="card-actions">
                                            <button
                                                className="btn-action btn-info btn-small"
                                                onClick={() => navigate(`/dashboard/candidates/${assessment.candidate.id}/info`)}
                                                title="View Candidate Info"
                                            >
                                                <Info size={14} />
                                                Info
                                            </button>
                                            <button
                                                className="btn-action btn-primary btn-small"
                                                onClick={() => navigate(`/dashboard/assessments/${assessment.id}/report`)}
                                                title="View Report"
                                            >
                                                <FileText size={14} />
                                                Report
                                            </button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                </div>
            )}

            {/* Table View */}
            {viewMode === 'table' && (
                <div className="assessments-table-container">
                {loading ? (
                    <div className="loading-state">Loading assessments...</div>
                ) : assessments.length === 0 ? (
                    <div className="empty-state">No assessments found</div>
                ) : (
                    <table className="assessments-table">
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
                                <th>ID</th>
                                <th>CANDIDATE</th>
                                <th>JOB</th>
                                <th>UPLOADED BY</th>
                                <th>MATCH</th>
                                <th>SCORE</th>
                                <th>STATUS</th>
                                <th>CREATED</th>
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
                                        <span className="hr-tag">
                                            <User size={12} />
                                            {assessment.uploadedBy || 'Unknown'}
                                        </span>
                                    </td>
                                    <td>
                                        <span className="match-score">
                                            {assessment.matchScore ? `${assessment.matchScore.toFixed(1)}%` : 'N/A'}
                                        </span>
                                    </td>
                                    <td>
                                        <strong>{assessment.score?.toFixed(1) || '0.0'}</strong> / {assessment.maxScore?.toFixed(1) || '5.0'}
                                    </td>
                                    <td>
                                        <span className={`status-badge ${getStatusBadgeClass(assessment.status)}`}>
                                            {assessment.status || 'pending'}
                                        </span>
                                    </td>
                                    <td>{formatDate(assessment.createdAt)}</td>
                                    <td>
                                        <div className="action-buttons">
                                            <button
                                                className="btn-action btn-info"
                                                onClick={() => navigate(`/dashboard/candidates/${assessment.candidate.id}/info`)}
                                                title="View Candidate Info"
                                            >
                                                <Info size={14} />
                                                Info
                                            </button>
                                            <button
                                                className="btn-action btn-primary"
                                                onClick={() => navigate(`/dashboard/assessments/${assessment.id}/report`)}
                                                title="View Report"
                                            >
                                                <FileText size={14} />
                                                Report
                                            </button>
                                            <button
                                                className="btn-action btn-warning"
                                                onClick={() => handleRecompute(assessment.id)}
                                                disabled={recomputingIds.has(assessment.id)}
                                                title="Recompute Score"
                                            >
                                                <RefreshCw size={14} className={recomputingIds.has(assessment.id) ? 'spinning' : ''} />
                                                {recomputingIds.has(assessment.id) ? 'Computing...' : 'Recompute'}
                                            </button>
                                            <button
                                                className="btn-action btn-danger"
                                                onClick={() => handleDelete(assessment.id)}
                                                title="Delete Assessment"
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
            )}
        </div>
    );
};

export default AssessmentsPage;
