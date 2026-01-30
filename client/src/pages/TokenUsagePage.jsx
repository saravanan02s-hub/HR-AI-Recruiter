import React, { useState, useEffect } from 'react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './TokenUsagePage.css';

const TokenUsagePage = () => {
  const [sessionStats, setSessionStats] = useState(null);
  const [operationStats, setOperationStats] = useState({});
  const [recentLogs, setRecentLogs] = useState([]);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isAdmin, setIsAdmin] = useState(false);

  // Check if user is admin
  React.useEffect(() => {
    const user = localStorage.getItem('user');
    if (user) {
      try {
        const userData = JSON.parse(user);
        setIsAdmin(userData.role === 0);
        if (userData.role !== 0) {
          setError('Access denied. Admin privileges required.');
          setLoading(false);
        }
      } catch (e) {
        console.error('Error parsing user data:', e);
        setError('Authentication error');
        setLoading(false);
      }
    } else {
      setError('Not authenticated');
      setLoading(false);
    }
  }, []);

  const fetchTokenUsage = async () => {
    try {
      setError(null);
      
      // Fetch session stats
      const sessionRes = await fetch(getApiUrl(API_ENDPOINTS.TOKEN_USAGE_SESSION), {
        credentials: 'include'
      });
      if (!sessionRes.ok) throw new Error('Failed to fetch session stats');
      const sessionData = await sessionRes.json();
      setSessionStats(sessionData);

      // Fetch operation stats
      const operationRes = await fetch(getApiUrl(API_ENDPOINTS.TOKEN_USAGE_BY_OPERATION), {
        credentials: 'include'
      });
      if (!operationRes.ok) throw new Error('Failed to fetch operation stats');
      const operationData = await operationRes.json();
      setOperationStats(operationData);

      // Fetch recent logs
      const recentRes = await fetch(getApiUrl(`${API_ENDPOINTS.TOKEN_USAGE_RECENT}?limit=20`), {
        credentials: 'include'
      });
      if (!recentRes.ok) throw new Error('Failed to fetch recent logs');
      const recentData = await recentRes.json();
      setRecentLogs(recentData.logs || []);

      setLoading(false);
    } catch (error) {
      console.error('Error fetching token usage:', error);
      setError(error.message);
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      fetchTokenUsage();

      if (autoRefresh) {
        const interval = setInterval(fetchTokenUsage, 3000);
        return () => clearInterval(interval);
      }
    }
  }, [autoRefresh, isAdmin]);

  const handleResetSession = async () => {
    if (window.confirm('Are you sure you want to reset session statistics?')) {
      try {
        await fetch(getApiUrl('/api/token-usage/reset-session'), {
          method: 'POST',
          credentials: 'include'
        });
        fetchTokenUsage();
      } catch (error) {
        console.error('Error resetting session:', error);
      }
    }
  };

  const formatCost = (cost) => {
    if (typeof cost !== 'number' || isNaN(cost)) return '$0.000000';
    return `$${cost.toFixed(6)}`;
  };

  const formatNumber = (num) => {
    if (typeof num !== 'number' || isNaN(num)) return '0';
    return num.toLocaleString();
  };

  const getOperationLabel = (operation) => {
    const labels = {
      'ats_matching': 'ATS Matching',
      'question_generation': 'Question Generation',
      'answer_evaluation': 'Answer Evaluation',
      'topic_extraction': 'Topic Extraction',
      'overall_feedback': 'Overall Feedback',
      'tts_synthesis': 'TTS Synthesis',
      'tts_synthesis_fallback': 'TTS Synthesis (Fallback)'
    };
    return labels[operation] || operation;
  };

  if (loading) {
    return (
      <div className="token-usage-page">
        <div className="loading">Loading token usage data...</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="token-usage-page">
        <div className="error-message">
          <h2>🔒 Access Denied</h2>
          <p>{error}</p>
          <p style={{ marginTop: '1rem', color: '#666' }}>
            This page is only accessible to administrators.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="token-usage-page">
      <div className="page-header">
        <h1>🔢 Token Usage Tracker</h1>
        <div className="header-actions">
          <label className="auto-refresh-toggle">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
            />
            <span>Auto-refresh (3s)</span>
          </label>
          <button onClick={fetchTokenUsage} className="btn-refresh">
            🔄 Refresh
          </button>
          <button onClick={handleResetSession} className="btn-reset">
            ↺ Reset Session
          </button>
        </div>
      </div>

      {/* Session Statistics */}
      {sessionStats && (
        <div className="stats-section">
          <h2>Current Session Statistics</h2>
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-label">API Calls</div>
              <div className="stat-value">{formatNumber(sessionStats.api_calls || 0)}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Input Tokens</div>
              <div className="stat-value">{formatNumber(sessionStats.input_tokens || 0)}</div>
              <div className="stat-cost">{formatCost(sessionStats.cost?.input || 0)}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Output Tokens</div>
              <div className="stat-value">{formatNumber(sessionStats.output_tokens || 0)}</div>
              <div className="stat-cost">{formatCost(sessionStats.cost?.output || 0)}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">TTS Characters</div>
              <div className="stat-value">{formatNumber(sessionStats.tts_characters || 0)}</div>
              <div className="stat-cost">{formatCost(sessionStats.cost?.tts || 0)}</div>
              <div className="stat-meta">{formatNumber(sessionStats.tts_requests || 0)} requests</div>
            </div>
            <div className="stat-card highlight">
              <div className="stat-label">Total Cost</div>
              <div className="stat-value">{formatNumber(sessionStats.total_tokens || 0)} tokens</div>
              <div className="stat-cost total">{formatCost(sessionStats.cost?.total || 0)}</div>
            </div>
          </div>
          <div className="session-info">
            Session started: {sessionStats.session_start ? new Date(sessionStats.session_start).toLocaleString() : 'N/A'}
          </div>
        </div>
      )}

      {/* Operation Breakdown */}
      <div className="stats-section">
        <h2>Usage by Operation</h2>
        <div className="operation-table-wrapper">
          {Object.keys(operationStats).length > 0 ? (
            <table className="operation-table">
              <thead>
                <tr>
                  <th>Operation</th>
                  <th>Calls</th>
                  <th>Input</th>
                  <th>Output</th>
                  <th>Total</th>
                  <th>Cost</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(operationStats).map(([operation, stats]) => (
                  <tr key={operation}>
                    <td className="operation-name">{getOperationLabel(operation)}</td>
                    <td>{formatNumber(stats.calls || 0)}</td>
                    <td>{formatNumber(stats.input_tokens || 0)}</td>
                    <td>{formatNumber(stats.output_tokens || 0)}</td>
                    <td>{formatNumber(stats.total_tokens || 0)}</td>
                    <td className="cost-cell">{formatCost(stats.total_cost || 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="no-data">No operations recorded yet</div>
          )}
        </div>
      </div>

      {/* Recent Logs */}
      <div className="stats-section">
        <h2>Recent Activity (Last 20)</h2>
        <div className="logs-container">
          {recentLogs.length > 0 ? (
            recentLogs.map((log, index) => (
              <div key={index} className="log-entry">
                <div className="log-header">
                  <span className="log-operation">{getOperationLabel(log.operation)}</span>
                  <span className="log-timestamp">
                    {log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : 'N/A'}
                  </span>
                </div>
                <div className="log-details">
                  {log.tokens ? (
                    <span className="log-token">
                      In: {formatNumber(log.tokens.input || 0)} | 
                      Out: {formatNumber(log.tokens.output || 0)} | 
                      Total: {formatNumber(log.tokens.total || 0)}
                    </span>
                  ) : log.characters ? (
                    <span className="log-token">
                      Characters: {formatNumber(log.characters)} | 
                      Language: {log.language || 'N/A'}
                    </span>
                  ) : (
                    <span className="log-token">No data</span>
                  )}
                  <span className="log-cost">
                    {log.cost ? (typeof log.cost === 'number' ? formatCost(log.cost) : formatCost(log.cost.total || 0)) : '$0.000000'}
                  </span>
                </div>
                {log.metadata && Object.keys(log.metadata).length > 0 && (
                  <div className="log-metadata">
                    {Object.entries(log.metadata).map(([key, value]) => (
                      <span key={key} className="metadata-item">
                        {key}: {String(value)}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          ) : (
            <div className="no-data">No recent activity</div>
          )}
        </div>
      </div>
    </div>
  );
};

export default TokenUsagePage;
