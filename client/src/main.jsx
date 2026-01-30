import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './index.css'

// Global fetch interceptor for 401 handling
const originalFetch = window.fetch;
let isLoggingOut = false;

const handleUnauthorized = () => {
    if (isLoggingOut) return;
    isLoggingOut = true;

    // Clear authentication data
    localStorage.removeItem('isAuthenticated');
    localStorage.removeItem('user');
    localStorage.removeItem('sessionId');
    localStorage.removeItem('rememberMe');
    
    // Clear cookies
    document.cookie.split(";").forEach((c) => {
        document.cookie = c
            .replace(/^ +/, "")
            .replace(/=.*/, "=;expires=" + new Date().toUTCString() + ";path=/");
    });

    // Reset flag after a delay to allow redirect
    setTimeout(() => {
        isLoggingOut = false;
    }, 1000);

    // Redirect to login page
    if (window.location.pathname !== '/login') {
        window.location.href = '/login';
    }
};

// Override global fetch to intercept 401 errors
window.fetch = async function(...args) {
    try {
        const response = await originalFetch.apply(this, args);
        
        // Check for 401 Unauthorized
        if (response.status === 401) {
            // Don't handle 401 for login endpoint (to avoid redirect loop)
            const url = args[0];
            if (url && typeof url === 'string' && !url.includes('/api/auth/login')) {
                console.warn('401 Unauthorized detected - Forcing logout');
                handleUnauthorized();
            }
        }
        
        return response;
    } catch (error) {
        throw error;
    }
};

ReactDOM.createRoot(document.getElementById('root')).render(
    <App />
)

