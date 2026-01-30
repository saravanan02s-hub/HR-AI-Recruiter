import React, { useState, useEffect } from 'react';
import { FileText, Users, Download, RefreshCw, Calendar } from 'lucide-react';
import { getApiUrl } from '../config/api';
import './LogsPage.css';

const LogsPage = () => {
    const [activeTab, setActiveTab] = useState('app'); // 'app' or 'users'
    const [appLogs, setAppLogs] = useState([]);
    const [userSessions, setUserSessions] = useState([]);
    const [loading, setLoading] = useState(false);
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');

    // Set default date range (last 7 days)
    useEffect(() => {
        const today = new Date();
        const weekAgo = new Date(today);
        weekAgo.setDate(weekAgo.getDate() - 7);
        
        setEndDate(today.toISOString().split('T')[0]);
        setStartDate(weekAgo.toISOString().split('T')[0]);
    }, []);

    // Fetch data when tab or dates change
    useEffect(() => {
        if (startDate && endDate) {
            if (activeTab === 'app') {
                fetchAppLogs();
            } else {
                fetchUserSessions();
            }
        }
    }, [activeTab, startDate, endDate]);

    const fetchAppLogs = async () => {
        setLoading(true);
        try {
            const params = new URLSearchParams();
            if (startDate) params.append('start_date', startDate);
            if (endDate) params.append('end_date', endDate);
            params.append('lines', '500');

            const res = await fetch(getApiUrl(`/api/admin/logs/app?${params}`), {
                credentials: 'include'
            });
            if (res.ok) {
                const data = await res.json();
                setAppLogs(data.logs || []);
            }
        } catch (err) {
            console.error('Error fetching app logs:', err);
        }
        setLoading(false);
    };

    const fetchUserSessions = async () => {
        setLoading(true);
        try {
            const params = new URLSearchParams();
            if (startDate) params.append('start_date', startDate);
            if (endDate) params.append('end_date', endDate);

            const res = await fetch(getApiUrl(`/api/admin/logs/users?${params}`), {
                credentials: 'include'
            });
            if (res.ok) {
                const data = await res.json();
                setUserSessions(data.sessions || []);
            }
        } catch (err) {
            console.error('Error fetching user sessions:', err);
        }
        setLoading(false);
    };


    const handleExportCSV = async () => {
        try {
            const params = new URLSearchParams();
            if (startDate) params.append('start_date', startDate);
            if (endDate) params.append('end_date', endDate);

            const endpoint = activeTab === 'app' 
                ? `/api/admin/logs/app/export?${params}`
                : `/api/admin/logs/users/export?${params}`;

            const res = await fetch(getApiUrl(endpoint), {
                credentials: 'include'
            });

            if (res.ok) {
                const blob = await res.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = activeTab === 'app' 
                    ? `app_logs_${startDate}_${endDate}.csv`
                    : `user_logins_${startDate}_${endDate}.csv`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);
            }
        } catch (err) {
            console.error('Error exporting CSV:', err);
            alert('Failed to export CSV');
        }
    };

    const handleRefresh = () => {
        if (activeTab === 'app') {
            fetchAppLogs();
        } else {
            fetchUserSessions();
        }
    };

    const getLogLevelClass = (level) => {
        if (level === 'ERROR') return 'log-error';
        if (level === 'WARNING') return 'log-warning';
        if (level === 'SUCCESS') return 'log-success';
        if (level === 'INFO') return 'log-info';
        if (level === 'HTTP') return 'log-http';
        return '';
    };

    const getLogLevelFromMessage = (message) => {
        if (!message) return 'INFO';
        if (message.includes('[ERROR]')) return 'ERROR';
        if (message.includes('[WARNING]')) return 'WARNING';
        if (message.includes('[SUCCESS]')) return 'SUCCESS';
        if (message.includes('POST /') || message.includes('GET /') || message.includes('DELETE /') || message.includes('PUT /')) return 'HTTP';
        return 'INFO';
    };

    return (
        <div className="logs-page">
            <div className="page-header">
                <div>
                    <h1>System Logs</h1>
                    <p className="page-subtitle">View all application logs including HTTP requests, resume parsing, ATS scoring, and user activity</p>
                </div>
            </div>

            {/* Tab Navigation */}
            <div className="logs-tabs">
                <button 
                    className={`tab-btn ${activeTab === 'app' ? 'active' : ''}`}
                    onClick={() => setActiveTab('app')}
                >
                    <FileText size={18} />
                    App Logs
                </button>
                <button 
                    className={`tab-btn ${activeTab === 'users' ? 'active' : ''}`}
                    onClick={() => setActiveTab('users')}
                >
                    <Users size={18} />
                    User Logins
                </button>
            </div>

            {/* Filters and Actions */}
            <div className="logs-controls">
                <div className="date-filters">
                    <div className="date-input-group">
                        <Calendar size={16} />
                        <input
                            type="date"
                            value={startDate}
                            onChange={(e) => setStartDate(e.target.value)}
                        />
                    </div>
                    <span className="date-separator">to</span>
                    <div className="date-input-group">
                        <Calendar size={16} />
                        <input
                            type="date"
                            value={endDate}
                            onChange={(e) => setEndDate(e.target.value)}
                        />
                    </div>
                </div>
                <div className="action-buttons">
                    <button className="btn-refresh" onClick={handleRefresh} disabled={loading}>
                        <RefreshCw size={16} className={loading ? 'spinning' : ''} />
                        Refresh
                    </button>
                    <button className="btn-export" onClick={handleExportCSV}>
                        <Download size={16} />
                        Export CSV
                    </button>
                </div>
            </div>

            {/* Content */}
            <div className="logs-content">
                {loading ? (
                    <div className="loading-state">Loading...</div>
                ) : activeTab === 'app' ? (
                    <div className="app-logs-container">
                        <div className="logs-count">{appLogs.length} log entries</div>
                        <div className="logs-table-wrapper">
                            <table className="logs-table">
                                <thead>
                                    <tr>
                                        <th style={{width: '100px'}}>Date</th>
                                        <th style={{width: '80px'}}>Time</th>
                                        <th style={{width: '80px'}}>Level</th>
                                        <th style={{width: '120px'}}>HR User</th>
                                        <th style={{minWidth: '500px'}}>Log Message</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {appLogs.map((log, idx) => {
                                        const level = log.level || getLogLevelFromMessage(log.message);
                                        return (
                                            <tr key={idx} className={getLogLevelClass(level)}>
                                                <td>{log.date}</td>
                                                <td>{log.time}</td>
                                                <td><span className={`level-badge level-${level?.toLowerCase()}`}>{level}</span></td>
                                                <td className="hr-user-cell">{log.hr_user || '-'}</td>
                                                <td className="log-message" title={log.message}>{log.message}</td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </div>
                ) : (
                    <div className="user-sessions-container">
                        {/* Day-wise login count summary */}
                        <div className="login-summary">
                            <h3>Daily Login Summary</h3>
                            <div className="summary-cards">
                                {Object.entries(
                                    userSessions.reduce((acc, session) => {
                                        const date = session.login_date;
                                        if (date) {
                                            acc[date] = (acc[date] || 0) + 1;
                                        }
                                        return acc;
                                    }, {})
                                ).sort((a, b) => b[0].localeCompare(a[0])).map(([date, count]) => (
                                    <div key={date} className="summary-card">
                                        <span className="summary-date">{date}</span>
                                        <span className="summary-count">{count}</span>
                                        <span className="summary-label">logins</span>
                                    </div>
                                ))}
                            </div>
                        </div>
                        
                        <div className="logs-count">{userSessions.length} login sessions</div>
                        <div className="logs-table-wrapper">
                            <table className="logs-table">
                                <thead>
                                    <tr>
                                        <th>Date</th>
                                        <th>HR User</th>
                                        <th>HR Email</th>
                                        <th>Login Time</th>
                                        <th>Logout Time</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {userSessions.map((session, idx) => (
                                        <tr key={idx}>
                                            <td>{session.login_date}</td>
                                            <td>{session.hr_user}</td>
                                            <td>{session.hr_email}</td>
                                            <td>{session.login_time}</td>
                                            <td className={session.logout_time === 'Active' ? 'active-session' : ''}>
                                                {session.logout_time}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
};

export default LogsPage;
