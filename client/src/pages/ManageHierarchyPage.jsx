import React, { useState, useEffect } from 'react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './ManageHierarchyPage.css';

const ManageHierarchyPage = () => {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [modalMode, setModalMode] = useState('add'); // 'add' or 'edit'
  const [selectedUser, setSelectedUser] = useState(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [error, setError] = useState(null);
  const [formData, setFormData] = useState({
    empid: '',
    emailid: '',
    name: '',
    role: 4,
    region: '',
    reports_to: null
  });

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

  const roleOptions = [
    { value: 0, label: 'Admin', color: '#667eea' },
    { value: 1, label: 'CHRO', color: '#ec4899' },
    { value: 2, label: 'Head Manager', color: '#3b82f6' },
    { value: 3, label: 'Manager', color: '#10b981' },
    { value: 4, label: 'Executive Manager', color: '#f59e0b' }
  ];

  useEffect(() => {
    if (isAdmin) {
      fetchUsers();
    }
  }, [isAdmin]);

  const fetchUsers = async () => {
    try {
      const response = await fetch(getApiUrl(API_ENDPOINTS.HIERARCHY_USERS), {
        credentials: 'include', // Send session cookie
        headers: {
          'Content-Type': 'application/json'
        }
      });

      if (response.ok) {
        const data = await response.json();
        setUsers(data);
      } else if (response.status === 403) {
        alert('Access denied. Admin privileges required.');
      }
      setLoading(false);
    } catch (error) {
      console.error('Error fetching users:', error);
      setLoading(false);
    }
  };

  const handleAddUser = () => {
    setModalMode('add');
    setFormData({
      empid: '',
      emailid: '',
      name: '',
      role: 4,
      region: '',
      reports_to: null
    });
    setShowModal(true);
  };

  const handleEditUser = (user) => {
    setModalMode('edit');
    setSelectedUser(user);
    setFormData({
      empid: user.empid,
      emailid: user.emailid,
      name: user.name,
      role: user.role,
      region: user.region || '',
      reports_to: user.reports_to || null
    });
    setShowModal(true);
  };

  const handleDeleteUser = async (empid) => {
    if (!window.confirm('Are you sure you want to deactivate this user?')) {
      return;
    }

    try {
      const response = await fetch(getApiUrl(API_ENDPOINTS.HIERARCHY_USER_BY_ID(empid)), {
        method: 'DELETE',
        credentials: 'include'
      });

      if (response.ok) {
        alert('User deactivated successfully');
        fetchUsers();
      } else {
        const error = await response.json();
        alert(`Error: ${error.detail}`);
      }
    } catch (error) {
      console.error('Error deleting user:', error);
      alert('Failed to deactivate user');
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    const url = modalMode === 'add'
      ? getApiUrl(API_ENDPOINTS.HIERARCHY_USERS)
      : getApiUrl(API_ENDPOINTS.HIERARCHY_USER_BY_ID(formData.empid));

    const method = modalMode === 'add' ? 'POST' : 'PUT';

    const payload = modalMode === 'add' ? formData : {
      emailid: formData.emailid,
      name: formData.name,
      role: formData.role,
      region: formData.region,
      reports_to: formData.reports_to || null
    };

    try {
      const response = await fetch(url, {
        method: method,
        credentials: 'include', // Send session cookie
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(payload)
      });

      if (response.ok) {
        alert(`User ${modalMode === 'add' ? 'created' : 'updated'} successfully`);
        setShowModal(false);
        fetchUsers();
      } else {
        const error = await response.json();
        alert(`Error: ${error.detail}`);
      }
    } catch (error) {
      console.error('Error saving user:', error);
      alert('Failed to save user');
    }
  };

  const getRoleLabel = (role) => {
    const roleOption = roleOptions.find(r => r.value === role);
    return roleOption ? roleOption.label : 'Unknown';
  };

  const getRoleColor = (role) => {
    const roleOption = roleOptions.find(r => r.value === role);
    return roleOption ? roleOption.color : '#666';
  };

  if (loading) {
    return (
      <div className="manage-hierarchy-page">
        <div className="loading">Loading hierarchy data...</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="manage-hierarchy-page">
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
    <div className="manage-hierarchy-page">
      <div className="page-header">
        <div className="header-content">
          <h1>👥 Manage HR Hierarchy</h1>
          <p>Add, edit, or remove users and define reporting structure</p>
        </div>
        <button onClick={handleAddUser} className="btn-add-user">
          ➕ Add New User
        </button>
      </div>

      <div className="users-section">
        <h2>👥 All HR Users ({users.length})</h2>
        <div className="users-table-wrapper">
          <table className="users-table">
            <thead>
              <tr>
                <th>Emp ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Region</th>
                <th>Reports To</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.empid}>
                  <td>{user.empid}</td>
                  <td>{user.name}</td>
                  <td>{user.emailid}</td>
                  <td>
                    <span
                      className="role-badge"
                      style={{ backgroundColor: getRoleColor(user.role) }}
                    >
                      {getRoleLabel(user.role)}
                    </span>
                  </td>
                  <td>{user.region || '-'}</td>
                  <td>{user.manager_name || '-'}</td>
                  <td>
                    <span className={`status-badge ${user.is_active ? 'active' : 'inactive'}`}>
                      {user.is_active ? 'Active' : 'Inactive'}
                    </span>
                  </td>
                  <td>
                    <div className="action-buttons">
                      <button
                        onClick={() => handleEditUser(user)}
                        className="btn-edit"
                        title="Edit User"
                      >
                        ✏️
                      </button>
                      <button
                        onClick={() => handleDeleteUser(user.empid)}
                        className="btn-delete"
                        title="Deactivate User"
                      >
                        🗑️
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal */}
      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2>{modalMode === 'add' ? '➕ Add New User' : '✏️ Edit User'}</h2>
              <button onClick={() => setShowModal(false)} className="btn-close">×</button>
            </div>
            <form onSubmit={handleSubmit} className="modal-form">
              {modalMode === 'add' && (
                <div className="form-group">
                  <label>Employee ID *</label>
                  <input
                    type="number"
                    value={formData.empid}
                    onChange={(e) => setFormData({ ...formData, empid: parseInt(e.target.value) })}
                    required
                    placeholder="Enter employee ID"
                  />
                </div>
              )}

              <div className="form-group">
                <label>Name *</label>
                <input
                  type="text"
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  required
                  placeholder="Enter full name"
                />
              </div>

              <div className="form-group">
                <label>Email *</label>
                <input
                  type="email"
                  value={formData.emailid}
                  onChange={(e) => setFormData({ ...formData, emailid: e.target.value })}
                  required
                  placeholder="user@matrimony.com"
                />
              </div>

              <div className="form-group">
                <label>Role *</label>
                <select
                  value={formData.role}
                  onChange={(e) => setFormData({ ...formData, role: parseInt(e.target.value) })}
                  required
                >
                  {roleOptions.map((role) => (
                    <option key={role.value} value={role.value}>
                      {role.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label>Region</label>
                <input
                  type="text"
                  value={formData.region}
                  onChange={(e) => setFormData({ ...formData, region: e.target.value })}
                  placeholder="e.g., North, South, Beliciaa"
                />
              </div>

              <div className="form-group">
                <label>Reports To (Emp ID)</label>
                <select
                  value={formData.reports_to || ''}
                  onChange={(e) => setFormData({
                    ...formData,
                    reports_to: e.target.value ? parseInt(e.target.value) : null
                  })}
                >
                  <option value="">None (Top Level)</option>
                  {users
                    .filter(u => u.empid !== formData.empid)
                    .map((user) => (
                      <option key={user.empid} value={user.empid}>
                        {user.empid} - {user.name} ({getRoleLabel(user.role)})
                      </option>
                    ))}
                </select>
              </div>

              <div className="form-actions">
                <button type="button" onClick={() => setShowModal(false)} className="btn-cancel">
                  Cancel
                </button>
                <button type="submit" className="btn-submit">
                  {modalMode === 'add' ? 'Create User' : 'Update User'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default ManageHierarchyPage;
