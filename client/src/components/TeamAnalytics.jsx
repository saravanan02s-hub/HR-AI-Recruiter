import React, { useState, useEffect } from 'react';
import { Users, TrendingUp, ChevronRight, ArrowLeft, Briefcase, FileText, Award } from 'lucide-react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './TeamAnalytics.css';

const TeamAnalytics = () => {
    const [teamData, setTeamData] = useState(null);
    const [regionData, setRegionData] = useState([]);
    const [roleData, setRoleData] = useState([]);
    const [loading, setLoading] = useState(true);
    const [drillDownStack, setDrillDownStack] = useState([]);
    const [currentView, setCurrentView] = useState(null);
    const [currentEmpid, setCurrentEmpid] = useState(null);

    useEffect(() => {
        fetchAnalytics();
    }, []);

    const fetchAnalytics = async (targetEmpid = null) => {
        setLoading(true);
        try {
            // If targetEmpid is provided, we need to temporarily switch context
            // For now, we'll fetch the team performance which shows direct reports
            const teamRes = await fetch(getApiUrl(API_ENDPOINTS.ANALYTICS_TEAM_PERFORMANCE), {
                credentials: 'include'
            });
            if (teamRes.ok) {
                const data = await teamRes.json();
                setTeamData(data);
                setCurrentView(data.current_user);
                setCurrentEmpid(data.current_user.empid);
            }

            // Fetch region performance
            const regionRes = await fetch(getApiUrl(API_ENDPOINTS.ANALYTICS_REGION_PERFORMANCE), {
                credentials: 'include'
            });
            if (regionRes.ok) {
                const data = await regionRes.json();
                setRegionData(data.regions);
            }

            // Fetch role distribution
            const roleRes = await fetch(getApiUrl(API_ENDPOINTS.ANALYTICS_ROLE_DISTRIBUTION), {
                credentials: 'include'
            });
            if (roleRes.ok) {
                const data = await roleRes.json();
                setRoleData(data.roles);
            }
        } catch (error) {
            console.error('Error fetching analytics:', error);
        } finally {
            setLoading(false);
        }
    };

    const fetchTeamForMember = async (member) => {
        setLoading(true);
        try {
            // Fetch subordinates for this specific member
            const response = await fetch(getApiUrl(API_ENDPOINTS.ANALYTICS_TEAM_PERFORMANCE_BY_ID(member.empid)), {
                credentials: 'include'
            });
            
            if (response.ok) {
                const data = await response.json();
                return data;
            }
        } catch (error) {
            console.error('Error fetching team for member:', error);
        } finally {
            setLoading(false);
        }
        return null;
    };

    const handleDrillDown = async (member) => {
        if (!member.has_subordinates) {
            console.log('No subordinates for', member.name);
            return;
        }

        console.log('Drilling down to', member.name);

        // Save current state to stack
        setDrillDownStack([...drillDownStack, { 
            teamData: teamData, 
            currentView: currentView,
            empid: currentEmpid 
        }]);

        // Fetch team data for this member
        const memberTeamData = await fetchTeamForMember(member);
        
        if (memberTeamData) {
            setTeamData(memberTeamData);
            setCurrentView(member);
            setCurrentEmpid(member.empid);
        }
    };

    const handleDrillUp = () => {
        if (drillDownStack.length === 0) return;

        console.log('Drilling up');

        const previous = drillDownStack[drillDownStack.length - 1];
        setTeamData(previous.teamData);
        setCurrentView(previous.currentView);
        setCurrentEmpid(previous.empid);
        setDrillDownStack(drillDownStack.slice(0, -1));
    };

    const getRoleColor = (role) => {
        const colors = {
            0: '#5B6FED', // Admin - Blue
            1: '#EC4899', // CHRO - Pink
            2: '#06B6D4', // Head Manager - Cyan
            3: '#10B981', // Manager - Green
            4: '#F59E0B'  // Executive Manager - Orange
        };
        return colors[role] || '#6B7280';
    };

    if (loading) {
        return (
            <div className="team-analytics-loading">
                <div className="spinner"></div>
                <p>Loading analytics...</p>
            </div>
        );
    }

    return (
        <div className="team-analytics-container">
            {/* Breadcrumb Navigation */}
            {drillDownStack.length > 0 && (
                <div className="breadcrumb-nav">
                    <button className="btn-back" onClick={handleDrillUp}>
                        <ArrowLeft size={18} />
                        Back to {drillDownStack[drillDownStack.length - 1].currentView.name}
                    </button>
                </div>
            )}

            {/* Current View Header */}
            {currentView && (
                <div className="current-view-header">
                    <div className="view-title">
                        <Users size={24} />
                        <div>
                            <h3>{currentView.name}'s Team</h3>
                            <p className="view-subtitle">{currentView.role_name}</p>
                        </div>
                    </div>
                </div>
            )}

            {/* Team Members Grid */}
            {teamData && teamData.team_members.length > 0 ? (
                <div className="team-members-section">
                    <h3 className="section-title">
                        <Users size={20} />
                        Direct Reports ({teamData.team_members.length})
                    </h3>
                    <div className="team-members-grid">
                        {teamData.team_members.map((member) => (
                            <div
                                key={member.empid}
                                className={`team-member-card ${member.has_subordinates ? 'clickable' : ''}`}
                                onClick={() => {
                                    console.log('Card clicked:', member.name, 'Has subordinates:', member.has_subordinates);
                                    if (member.has_subordinates) {
                                        handleDrillDown(member);
                                    }
                                }}
                                style={{ borderLeftColor: getRoleColor(member.role) }}
                            >
                                <div className="member-header">
                                    <div className="member-info">
                                        <div className="member-avatar" style={{ backgroundColor: getRoleColor(member.role) }}>
                                            {member.name.charAt(0).toUpperCase()}
                                        </div>
                                        <div>
                                            <h4>{member.name}</h4>
                                            <p className="member-role">{member.role_name}</p>
                                            <p className="member-email">{member.email}</p>
                                            <span className="member-region">{member.region}</span>
                                        </div>
                                    </div>
                                    <div className="member-empid">
                                        Emp ID: {member.empid}
                                    </div>
                                </div>

                                <div className="member-stats">
                                    <div className="stat-item">
                                        <Briefcase size={16} />
                                        <div>
                                            <div className="stat-value">{member.jobs_posted}</div>
                                            <div className="stat-label">Jobs Posted</div>
                                        </div>
                                    </div>
                                    <div className="stat-item">
                                        <Users size={16} />
                                        <div>
                                            <div className="stat-value">{member.candidates}</div>
                                            <div className="stat-label">Candidates</div>
                                        </div>
                                    </div>
                                    <div className="stat-item">
                                        <FileText size={16} />
                                        <div>
                                            <div className="stat-value">{member.assessments}</div>
                                            <div className="stat-label">Assessments</div>
                                        </div>
                                    </div>
                                    <div className="stat-item">
                                        <Award size={16} />
                                        <div>
                                            <div className="stat-value">{member.avg_score}%</div>
                                            <div className="stat-label">Avg Score</div>
                                        </div>
                                    </div>
                                </div>

                                {member.has_subordinates && (
                                    <div className="member-footer">
                                        <span className="drill-down-hint">
                                            <TrendingUp size={14} />
                                            Click to view team
                                        </span>
                                        <ChevronRight size={18} />
                                    </div>
                                )}
                            </div>
                        ))}
                    </div>
                </div>
            ) : (
                <div className="no-reports-message">
                    <Users size={48} />
                    <h3>No Direct Reports</h3>
                    <p>{currentView?.name} doesn't have any team members reporting to them.</p>
                </div>
            )}

            {/* Analytics Grid */}
            <div className="analytics-grid">
                {/* Region-wise Performance */}
                <div className="analytics-card">
                    <div className="card-header">
                        <TrendingUp size={20} />
                        <h3>Region-wise Performance</h3>
                    </div>
                    <div className="analytics-content">
                        {regionData.length > 0 ? (
                            <table className="analytics-table">
                                <thead>
                                    <tr>
                                        <th>Region</th>
                                        <th>Candidates</th>
                                        <th>Avg Score</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {regionData.map((region, index) => (
                                        <tr key={index}>
                                            <td>
                                                <span className="region-badge">{region.region}</span>
                                            </td>
                                            <td className="text-center">{region.candidates}</td>
                                            <td className="text-center">
                                                <span className="score-badge" style={{
                                                    backgroundColor: region.avg_score >= 8 ? '#10B981' : 
                                                                   region.avg_score >= 5 ? '#F59E0B' : '#EF4444'
                                                }}>
                                                    {region.avg_score}%
                                                </span>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        ) : (
                            <div className="no-data">No regional data available</div>
                        )}
                    </div>
                </div>

                {/* Role Distribution */}
                <div className="analytics-card">
                    <div className="card-header">
                        <Users size={20} />
                        <h3>Role Distribution</h3>
                    </div>
                    <div className="analytics-content">
                        {roleData.length > 0 ? (
                            <table className="analytics-table">
                                <thead>
                                    <tr>
                                        <th>Role</th>
                                        <th>Count</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {roleData.map((role, index) => (
                                        <tr key={index}>
                                            <td>
                                                <span 
                                                    className="role-badge" 
                                                    style={{ backgroundColor: getRoleColor(role.role) }}
                                                >
                                                    {role.role_name}
                                                </span>
                                            </td>
                                            <td className="text-center">
                                                <strong>{role.count}</strong>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        ) : (
                            <div className="no-data">No role data available</div>
                        )}
                    </div>
                </div>
            </div>
        </div>
    );
};

export default TeamAnalytics;
