import React, { useState, useEffect } from 'react';
import { Upload, FileText, CheckCircle, AlertCircle } from 'lucide-react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './UploadResumePage.css';

const UploadResumePage = () => {
    const [jobs, setJobs] = useState([]);
    const [selectedJob, setSelectedJob] = useState('');
    const [file, setFile] = useState(null);
    const [fileName, setFileName] = useState('');
    const [customPrompt, setCustomPrompt] = useState('');
    const [showCustomPrompt, setShowCustomPrompt] = useState('');
    const [loading, setLoading] = useState(false);
    const [result, setResult] = useState(null);
    const [error, setError] = useState('');

    useEffect(() => {
        fetchJobs();
    }, []);

    const fetchJobs = async () => {
        try {
            const response = await fetch(getApiUrl(`${API_ENDPOINTS.JOBS}?active_only=true`), {
                credentials: 'include'
            });
            if (response.ok) {
                const data = await response.json();
                setJobs(data.jobs || []);
            }
        } catch (err) {
            console.error('Error fetching jobs:', err);
        }
    };

    const handleFileSelect = (selectedFile) => {
        const allowedTypes = ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'];
        
        if (!allowedTypes.includes(selectedFile.type)) {
            setError('Only PDF and DOCX files are accepted');
            return;
        }

        setFile(selectedFile);
        setFileName(selectedFile.name);
        setError('');
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError('');
        setResult(null);

        if (!selectedJob || !file) {
            setError('Please select a job and upload a resume');
            return;
        }

        setLoading(true);

        try {
            const formData = new FormData();
            formData.append('job_id', selectedJob);
            formData.append('file', file);

            const response = await fetch(getApiUrl(API_ENDPOINTS.APPLICATIONS), {
                method: 'POST',
                credentials: 'include',
                body: formData
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.detail || 'Failed to process resume');
            }

            const data = await response.json();
            setResult(data);
            setFile(null);
            setFileName('');
            setSelectedJob('');
        } catch (err) {
            setError(err.message || 'Failed to upload resume');
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="upload-resume-page">
            <div className="page-header">
                <h1>Upload Resume</h1>
                <p>Upload and analyze candidate resumes against job requirements.</p>
            </div>

            <div className="upload-container">
                <form onSubmit={handleSubmit} className="upload-form">
                    <div className="form-section">
                        <label>Select Job Role *</label>
                        <select value={selectedJob} onChange={(e) => setSelectedJob(e.target.value)} required>
                            <option value="">-- Choose a Role --</option>
                            {jobs.map(job => (
                                <option key={job.id} value={job.id}>{job.title} - {job.location}</option>
                            ))}
                        </select>
                    </div>

                    <div className="form-section">
                        <label>Choose Resume *</label>
                        <div className="file-upload">
                            <input type="file" accept=".pdf,.docx" onChange={(e) => handleFileSelect(e.target.files[0])} />
                            {fileName && <span>{fileName}</span>}
                        </div>
                        <p className="help-text">Name and email will be automatically extracted from the resume</p>
                    </div>

                    {error && <div className="error-message">{error}</div>}

                    <button type="submit" disabled={loading}>
                        {loading ? 'Processing...' : 'Upload & Process'}
                    </button>
                </form>

                {result && (
                    <div className="result-card">
                        <h2>Match Score: {result.match_score}%</h2>
                        <p>Status: {result.status}</p>
                    </div>
                )}
            </div>
        </div>
    );
};

export default UploadResumePage;
