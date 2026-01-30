import React, { useState, useEffect } from 'react';
import { X, Upload } from 'lucide-react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './CreateJobModal.css';

const CreateJobModal = ({ mode, onClose, onJobCreated, job = null }) => {
    const isEditMode = !!job;
    
    const [formData, setFormData] = useState({
        title: '',
        location: '',
        job_type: 'Full-Time',
        experience_required: '',
        description: '',
        vacancies: '1',
        skills: '',
        question_generation_type: 'dynamic'
    });
    const [file, setFile] = useState(null);
    const [fileName, setFileName] = useState('');
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [extracting, setExtracting] = useState(false);

    // Populate form when editing
    useEffect(() => {
        if (isEditMode && job) {
            setFormData({
                title: job.title || '',
                location: job.location || '',
                job_type: job.job_type || 'Full-Time',
                experience_required: job.experience_required || '',
                description: job.description || '',
                vacancies: '1',
                skills: '',
                question_generation_type: job.question_generation_type || 'dynamic'
            });
        }
    }, [isEditMode, job]);

    const handleFileChange = async (e) => {
        const selectedFile = e.target.files[0];
        if (selectedFile) {
            // Only allow PDF and DOCX files
            const allowedExtensions = ['.pdf', '.docx'];
            const fileExtension = selectedFile.name.toLowerCase().substring(selectedFile.name.lastIndexOf('.'));
            
            if (!allowedExtensions.includes(fileExtension)) {
                setError('Only PDF and DOCX files are accepted');
                setFile(null);
                setFileName('');
                return;
            }

            setFile(selectedFile);
            setFileName(selectedFile.name);
            setError('');

            // Auto-extract JD from file using backend
            await extractJDFromFile(selectedFile);
        }
    };

    const extractJDFromFile = async (file) => {
        setExtracting(true);
        setError('');
        
        try {
            // Send file to backend for parsing
            const formData = new FormData();
            formData.append('file', file);
            
            const response = await fetch(getApiUrl('/api/jobs/parse-jd'), {
                method: 'POST',
                body: formData,
                credentials: 'include'
            });
            
            if (!response.ok) {
                const errorData = await response.json().catch(() => ({ detail: 'Failed to parse job description' }));
                throw new Error(errorData.detail || 'Failed to parse job description');
            }
            
            const result = await response.json();
            
            if (result.status === 'success' && result.data) {
                // Populate form with parsed data
                setFormData(prev => ({
                    ...prev,
                    title: result.data.title || prev.title,
                    location: result.data.location || prev.location,
                    job_type: result.data.job_type || prev.job_type,
                    experience_required: result.data.experience_required || prev.experience_required,
                    description: result.data.description || prev.description
                }));
            } else {
                throw new Error('Invalid response from server');
            }
        } catch (error) {
            console.error('Error extracting JD:', error);
            setError(error.message || 'Failed to extract job description from file. Please fill the form manually.');
        } finally {
            setExtracting(false);
        }
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError('');

        if (!formData.title || !formData.location || !formData.experience_required || !formData.description) {
            setError('Please fill all required fields');
            return;
        }

        setLoading(true);

        try {
            const url = isEditMode 
                ? getApiUrl(API_ENDPOINTS.JOB_BY_ID(job.id))
                : getApiUrl(API_ENDPOINTS.JOBS);
            
            const method = isEditMode ? 'PUT' : 'POST';
            
            const response = await fetch(url, {
                method: method,
                headers: {
                    'Content-Type': 'application/json'
                },
                credentials: 'include',
                body: JSON.stringify({
                    title: formData.title,
                    location: formData.location,
                    job_type: formData.job_type,
                    experience_required: formData.experience_required,
                    description: formData.description,
                    question_generation_type: formData.question_generation_type
                })
            });

            if (!response.ok) {
                const errorData = await response.json().catch(() => ({ detail: 'Failed to save job' }));
                throw new Error(errorData.detail || `Failed to ${isEditMode ? 'update' : 'create'} job`);
            }

            onJobCreated();
        } catch (error) {
            console.error(`Error ${isEditMode ? 'updating' : 'creating'} job:`, error);
            setError(error.message || `Failed to ${isEditMode ? 'update' : 'create'} job. Please try again.`);
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="modal-overlay" onClick={onClose}>
            <div className="create-job-modal" onClick={(e) => e.stopPropagation()}>
                <div className="modal-header">
                    <h2>{isEditMode ? 'Edit Job' : (mode === 'upload' ? 'Upload Job Description' : 'Create Job Manually')}</h2>
                    <button className="btn-close" onClick={onClose}>
                        <X size={24} />
                    </button>
                </div>

                <form onSubmit={handleSubmit} className="job-form">
                    {!isEditMode && mode === 'upload' && (
                        <div className="form-section">
                            <label>Upload JD File</label>
                            <div className="file-upload-area">
                                <input
                                    type="file"
                                    id="jd-upload"
                                    accept=".pdf,.docx"
                                    onChange={handleFileChange}
                                    style={{ display: 'none' }}
                                />
                                <label htmlFor="jd-upload" className="file-upload-label">
                                    {fileName ? (
                                        <>
                                            <span className="file-name">{fileName}</span>
                                            {extracting && <span className="extracting">Extracting...</span>}
                                        </>
                                    ) : (
                                        <>
                                            <Upload size={32} />
                                            <span>Choose a file or drag & drop it here</span>
                                            <span className="file-hint">PDF, DOCX only</span>
                                        </>
                                    )}
                                </label>
                            </div>
                        </div>
                    )}

                    <div className="form-row">
                        <div className="form-group">
                            <label>Job Title *</label>
                            <input
                                type="text"
                                value={formData.title}
                                onChange={(e) => setFormData({ ...formData, title: e.target.value })}
                                placeholder="e.g., Machine Learning Engineer"
                                required
                            />
                        </div>

                        <div className="form-group">
                            <label>Location *</label>
                            <input
                                type="text"
                                value={formData.location}
                                onChange={(e) => setFormData({ ...formData, location: e.target.value })}
                                placeholder="e.g., Chennai, India"
                                required
                            />
                        </div>
                    </div>

                    <div className="form-row">
                        <div className="form-group">
                            <label>Job Type *</label>
                            <select
                                value={formData.job_type}
                                onChange={(e) => setFormData({ ...formData, job_type: e.target.value })}
                            >
                                <option value="Full-Time">Full-Time</option>
                                <option value="Part-Time">Part-Time</option>
                                <option value="Contract">Contract</option>
                                <option value="Internship">Internship</option>
                            </select>
                        </div>

                        <div className="form-group">
                            <label>Experience Required *</label>
                            <input
                                type="text"
                                value={formData.experience_required}
                                onChange={(e) => setFormData({ ...formData, experience_required: e.target.value })}
                                placeholder="e.g., 2+ Years"
                                required
                            />
                        </div>
                    </div>

                    <div className="form-group">
                        <label>Job Description *</label>
                        <textarea
                            value={formData.description}
                            onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                            placeholder="Enter the complete job description including responsibilities, requirements, and qualifications..."
                            rows={12}
                            required
                        />
                        <div className="char-count">{formData.description.length} characters</div>
                    </div>

                    <div className="form-group">
                        <label>Question Generation Type *</label>
                        <select
                            value={formData.question_generation_type}
                            onChange={(e) => setFormData({ ...formData, question_generation_type: e.target.value })}
                            required
                        >
                            <option value="dynamic">AI-Generated Questions</option>
                            <option value="static">Static Questions</option>
                        </select>
                        <small className="form-hint">Choose whether questions should be dynamically generated by AI or use pre-defined static questions</small>
                    </div>

                    {error && (
                        <div className="error-message">
                            {error}
                        </div>
                    )}

                    <div className="modal-footer">
                        <button type="button" className="btn-secondary" onClick={onClose}>
                            Cancel
                        </button>
                        <button type="submit" className="btn-primary" disabled={loading}>
                            {loading ? (isEditMode ? 'Updating...' : 'Creating...') : (isEditMode ? 'Update Job' : 'Create Job')}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
};

export default CreateJobModal;


