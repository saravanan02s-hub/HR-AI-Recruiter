import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Eye, Download, Trash2, Phone, Briefcase, Calendar, User, Search, Send, Copy, Check, CheckCircle } from 'lucide-react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './CandidatesPage.css';

const RESUME_THRESHOLD = import.meta.env.VITE_RESUME_THRESHOLD || '50';
const SCORE_THRESHOLD =  RESUME_THRESHOLD ; // This should match the backend .env value

const CandidatesPage = () => {
    const navigate = useNavigate();
    const [candidates, setCandidates] = useState([]);
    const [filteredCandidates, setFilteredCandidates] = useState([]);
    const [hrUsers, setHrUsers] = useState([]);
    const [loading, setLoading] = useState(true);
    const [deleteConfirm, setDeleteConfirm] = useState(null);
    
    // Filter and sort states
    const [selectedHr, setSelectedHr] = useState('all');
    const [sortBy, setSortBy] = useState('date');
    const [statusFilter, setStatusFilter] = useState('all');
    const [searchQuery, setSearchQuery] = useState('');
    
    // Invite management
    const [showInviteDropdown, setShowInviteDropdown] = useState(null);
    const [generatingLink, setGeneratingLink] = useState(false);
    const [copiedLink, setCopiedLink] = useState(false);

    useEffect(() => {
        fetchCandidates();
        fetchHrUsers();
    }, []);

    useEffect(() => {
        applyFiltersAndSort();
    }, [candidates, selectedHr, sortBy, statusFilter, searchQuery]);

    // Close dropdown when clicking outside
    useEffect(() => {
        const handleClickOutside = (event) => {
            if (showInviteDropdown && !event.target.closest('.invite-dropdown-container')) {
                setShowInviteDropdown(null);
            }
        };
        
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, [showInviteDropdown]);

    const fetchCandidates = async () => {
        try {
            const res = await fetch(getApiUrl(`${API_ENDPOINTS.CANDIDATES}?page=1&limit=1000`), {
                credentials: 'include'
            });
            if (res.ok) {
                const data = await res.json();
                setCandidates(data.items || []);
            }
            setLoading(false);
        } catch (err) {
            console.error('Error fetching candidates:', err);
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

    const applyFiltersAndSort = () => {
        let filtered = [...candidates];

        // Filter by search query
        if (searchQuery.trim()) {
            const query = searchQuery.toLowerCase();
            filtered = filtered.filter(c => 
                (c.name || '').toLowerCase().includes(query) ||
                (c.email || '').toLowerCase().includes(query) ||
                (c.overallScore || 0).toString().includes(query)
            );
        }

        // Filter by HR
        if (selectedHr !== 'all') {
            filtered = filtered.filter(c => c.uploadedByEmpid === parseInt(selectedHr));
        }

        // Filter by status (accepted/rejected based on threshold)
        if (statusFilter === 'accepted') {
            filtered = filtered.filter(c => (c.overallScore || 0) >= SCORE_THRESHOLD);
        } else if (statusFilter === 'rejected') {
            filtered = filtered.filter(c => (c.overallScore || 0) < SCORE_THRESHOLD);
        }

        // Sort
        filtered.sort((a, b) => {
            if (sortBy === 'date') {
                return new Date(b.createdAt) - new Date(a.createdAt);
            } else if (sortBy === 'name') {
                return (a.name || '').localeCompare(b.name || '');
            }
            return 0;
        });

        setFilteredCandidates(filtered);
    };

    const getScoreBadgeClass = (score) => {
        if (score >= 70) return 'score-high';
        if (score >= 40) return 'score-mid';
        return 'score-low';
    };

    const handleViewCandidate = (candidateId) => {
        navigate(`/dashboard/candidates/${candidateId}/info`);
    };

    const handleViewResume = async (candidateId) => {
        try {
            const res = await fetch(getApiUrl(API_ENDPOINTS.CANDIDATE_RESUME(candidateId)), {
                credentials: 'include'
            });
            if (res.ok) {
                const data = await res.json();
                window.open(data.resume_url, '_blank');
            } else {
                alert('Failed to load resume');
            }
        } catch (err) {
            console.error('Error viewing resume:', err);
            alert('Error viewing resume');
        }
    };

    const handleDownloadResume = async (candidateId, candidateName) => {
        try {
            const res = await fetch(getApiUrl(API_ENDPOINTS.CANDIDATE_RESUME_DOWNLOAD(candidateId)), {
                credentials: 'include'
            });
            if (res.ok) {
                const blob = await res.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `${candidateName}_resume.pdf`;
                document.body.appendChild(a);
                a.click();
                window.URL.revokeObjectURL(url);
                document.body.removeChild(a);
            } else {
                alert('Failed to download resume');
            }
        } catch (err) {
            console.error('Error downloading resume:', err);
            alert('Error downloading resume');
        }
    };

    const handleDeleteCandidate = async (candidateId) => {
        if (deleteConfirm !== candidateId) {
            setDeleteConfirm(candidateId);
            setTimeout(() => setDeleteConfirm(null), 3000);
            return;
        }

        try {
            const res = await fetch(getApiUrl(API_ENDPOINTS.CANDIDATE_BY_ID(candidateId)), {
                method: 'DELETE',
                credentials: 'include'
            });
            
            if (res.ok) {
                setCandidates(candidates.filter(c => c.id !== candidateId));
                setDeleteConfirm(null);
                alert('Candidate deleted successfully');
            } else {
                alert('Failed to delete candidate');
            }
        } catch (err) {
            console.error('Error deleting candidate:', err);
            alert('Error deleting candidate');
        }
    };

    const handleGenerateLink = async (candidateId) => {
        setGeneratingLink(true);
        setShowInviteDropdown(null);
        
        try {
            const res = await fetch(getApiUrl(`/api/candidates/${candidateId}/generate-invite`), {
                method: 'POST',
                credentials: 'include'
            });
            
            if (res.ok) {
                const data = await res.json();
                
                // Copy link to clipboard
                await navigator.clipboard.writeText(data.invite_url);
                setCopiedLink(true);
                
                // Update candidate status in local state
                setCandidates(candidates.map(c => 
                    c.id === candidateId 
                        ? { ...c, inviteStatus: 'invited', inviteSource: 'generated_link' }
                        : c
                ));
                
                alert(`Invite link copied to clipboard!\n\nCandidate: ${data.candidate_name}\nLink: ${data.invite_url}`);
                
                setTimeout(() => setCopiedLink(false), 3000);
            } else {
                const errorData = await res.json();
                alert(`Failed to generate link: ${errorData.detail || 'Unknown error'}`);
            }
        } catch (err) {
            console.error('Error generating invite link:', err);
            alert('Error generating invite link');
        } finally {
            setGeneratingLink(false);
        }
    };

    const toggleInviteDropdown = (candidateId) => {
        setShowInviteDropdown(showInviteDropdown === candidateId ? null : candidateId);
    };

    const handleSendWhatsApp = async (candidateId, candidateName, phone) => {
        if (!phone) {
            alert('Candidate phone number not available');
            return;
        }
        
        setGeneratingLink(true);
        setShowInviteDropdown(null);
        
        try {
            const res = await fetch(getApiUrl(`/api/candidates/${candidateId}/send-whatsapp-invite`), {
                method: 'POST',
                credentials: 'include'
            });
            
            if (res.ok) {
                const data = await res.json();
                
                // Update candidate status
                setCandidates(candidates.map(c => 
                    c.id === candidateId 
                        ? { ...c, inviteStatus: 'invited', inviteSource: 'whatsapp' }
                        : c
                ));
                
                alert(data.success 
                    ? `WhatsApp invite sent successfully to ${candidateName} (${phone})`
                    : `Failed to send WhatsApp invite: ${data.message}`
                );
            } else {
                const errorData = await res.json();
                alert(`Failed to send WhatsApp invite: ${errorData.detail || 'Unknown error'}`);
            }
        } catch (err) {
            console.error('Error sending WhatsApp invite:', err);
            alert('Error sending WhatsApp invite');
        } finally {
            setGeneratingLink(false);
        }
    };

    const handleSendEmail = async (candidateId, candidateName, email) => {
        setGeneratingLink(true);
        setShowInviteDropdown(null);
        
        try {
            const res = await fetch(getApiUrl(`/api/candidates/${candidateId}/send-email-invite`), {
                method: 'POST',
                credentials: 'include'
            });
            
            if (res.ok) {
                const data = await res.json();
                
                // Update candidate status
                setCandidates(candidates.map(c => 
                    c.id === candidateId 
                        ? { ...c, inviteStatus: 'invited', inviteSource: 'email' }
                        : c
                ));
                
                alert(data.success 
                    ? `Email invite sent successfully to ${candidateName} (${email})`
                    : `Failed to send email invite: ${data.message}`
                );
            } else {
                const errorData = await res.json();
                alert(`Failed to send email invite: ${errorData.detail || 'Unknown error'}`);
            }
        } catch (err) {
            console.error('Error sending email invite:', err);
            alert('Error sending email invite');
        } finally {
            setGeneratingLink(false);
        }
    };

    const handleMarkAsJoined = async (candidateId, candidateName) => {
        if (!window.confirm(`Mark ${candidateName} as Joined?`)) {
            return;
        }
        
        try {
            const res = await fetch(getApiUrl(`/api/candidates/${candidateId}/update-status-joined`), {
                method: 'POST',
                credentials: 'include'
            });
            
            if (res.ok) {
                const data = await res.json();
                
                // Update candidate status
                setCandidates(candidates.map(c => 
                    c.id === candidateId 
                        ? { ...c, inviteStatus: 'joined' }
                        : c
                ));
                
                alert(`${candidateName} has been marked as Joined!`);
            } else {
                const errorData = await res.json();
                alert(`Failed to update status: ${errorData.detail || 'Unknown error'}`);
            }
        } catch (err) {
            console.error('Error updating status:', err);
            alert('Error updating status');
        }
    };

    const getInviteStatusBadge = (status) => {
        if (!status) return null;
        
        const statusConfig = {
            'invited': { label: 'Invited', className: 'status-invited' },
            'interviewed': { label: 'Interviewed', className: 'status-interviewed' },
            'joined': { label: 'Joined', className: 'status-joined' }
        };
        
        const config = statusConfig[status] || { label: status, className: 'status-default' };
        
        return (
            <span className={`invite-status-badge ${config.className}`}>
                {config.label}
            </span>
        );
    };

    return (
        <div className="candidates-page">
            <div className="page-header">
                <h1>Candidates</h1>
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
                        <option value="accepted">Accepted (≥{SCORE_THRESHOLD})</option>
                        <option value="rejected">Rejected (&lt;{SCORE_THRESHOLD})</option>
                    </select>
                    
                    <select 
                        className="filter-select"
                        value={sortBy}
                        onChange={(e) => setSortBy(e.target.value)}
                    >
                        <option value="date">Sort by Date</option>
                        <option value="name">Sort by Name</option>
                    </select>
                </div>
            </div>

            {loading ? (
                <div className="loading-state">Loading candidates...</div>
            ) : filteredCandidates.length === 0 ? (
                <div className="no-candidates">
                    <p>No candidates found</p>
                </div>
            ) : (
                <div className="candidates-grid">
                    {filteredCandidates.map((candidate) => (
                        <div key={candidate.id} className="candidate-card">
                            <div className="candidate-header">
                                <div className="candidate-info">
                                    <div className="candidate-name-row">
                                        <h3 className="candidate-name">{candidate.name || 'Unknown'}</h3>
                                        {getInviteStatusBadge(candidate.inviteStatus)}
                                    </div>
                                    <p className="candidate-email">{candidate.email || 'N/A'}</p>
                                    <span className="hr-tag">
                                        <User size={12} />
                                        {candidate.uploadedBy || 'No HR'}
                                    </span>
                                </div>
                                <div className={`score-badge ${getScoreBadgeClass(candidate.overallScore || 0)}`}>
                                    {candidate.overallScore || 0}
                                </div>
                            </div>

                            <div className="candidate-details">
                                <div className="detail-row">
                                    <Phone size={14} className="detail-icon" />
                                    <span className="detail-text">{candidate.phone || '—'}</span>
                                </div>
                                <div className="detail-row">
                                    <Briefcase size={14} className="detail-icon" />
                                    <span className="detail-text">{candidate.appliedRole || 'Telesales Executive'}</span>
                                </div>
                                <div className="detail-row">
                                    <Calendar size={14} className="detail-icon" />
                                    <span className="detail-text">
                                        {candidate.createdAt ? new Date(candidate.createdAt).toLocaleDateString() : '—'}
                                    </span>
                                </div>
                            </div>

                            <div className="candidate-actions">
                                <button 
                                    className="btn-card btn-view"
                                    onClick={() => handleViewCandidate(candidate.id)}
                                    title="View Candidate Info"
                                >
                                    <Eye size={14} />
                                    View
                                </button>
                                <button 
                                    className="btn-card btn-download"
                                    onClick={() => handleDownloadResume(candidate.id, candidate.name)}
                                    title="Download Resume"
                                >
                                    <Download size={14} />
                                    Download
                                </button>
                                
                                {/* Send Invite Button with Dropdown */}
                                <div className="invite-dropdown-container">
                                    <button 
                                        className="btn-card btn-invite"
                                        onClick={() => toggleInviteDropdown(candidate.id)}
                                        title="Send Invite"
                                        disabled={generatingLink}
                                    >
                                        <Send size={14} />
                                        {generatingLink ? 'Sending...' : 'Send Invite'}
                                    </button>
                                    
                                    {showInviteDropdown === candidate.id && (
                                        <div className="invite-dropdown">
                                            <button 
                                                className="dropdown-item"
                                                onClick={() => handleGenerateLink(candidate.id)}
                                            >
                                                {copiedLink ? <Check size={14} /> : <Copy size={14} />}
                                                Generate Link
                                            </button>
                                            <button 
                                                className="dropdown-item"
                                                onClick={() => handleSendWhatsApp(candidate.id, candidate.name, candidate.phone)}
                                                disabled={!candidate.phone}
                                            >
                                                <Phone size={14} />
                                                Send via WhatsApp
                                            </button>
                                            <button 
                                                className="dropdown-item"
                                                onClick={() => handleSendEmail(candidate.id, candidate.name, candidate.email)}
                                            >
                                                📧 Send via Email
                                            </button>
                                        </div>
                                    )}
                                </div>
                                
                                {/* Mark as Joined button - only show for interviewed candidates */}
                                {candidate.inviteStatus === 'interviewed' && (
                                    <button 
                                        className="btn-card btn-joined"
                                        onClick={() => handleMarkAsJoined(candidate.id, candidate.name)}
                                        title="Mark as Joined"
                                    >
                                        <CheckCircle size={14} />
                                        Mark Joined
                                    </button>
                                )}
                                
                                <button 
                                    className="btn-card btn-delete"
                                    onClick={() => handleDeleteCandidate(candidate.id)}
                                    title="Delete Candidate"
                                >
                                    <Trash2 size={14} />
                                </button>
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
};

export default CandidatesPage;
