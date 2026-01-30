// Centralized API client with 401 error handling
import { getApiUrl } from '../config/api';

// Flag to prevent multiple logout redirects
let isLoggingOut = false;

/**
 * Handle 401 Unauthorized errors by forcing logout
 */
const handleUnauthorized = () => {
    if (isLoggingOut) return; // Prevent multiple redirects
    isLoggingOut = true;

    // Clear authentication data
    localStorage.removeItem('isAuthenticated');
    localStorage.removeItem('user');
    localStorage.removeItem('sessionId');
    
    // Clear any other session-related data
    document.cookie.split(";").forEach((c) => {
        document.cookie = c
            .replace(/^ +/, "")
            .replace(/=.*/, "=;expires=" + new Date().toUTCString() + ";path=/");
    });

    // Redirect to login page
    window.location.href = '/login';
};

/**
 * Enhanced fetch wrapper that handles 401 errors globally
 * @param {string} url - API endpoint
 * @param {object} options - Fetch options
 * @returns {Promise<Response>}
 */
export const apiFetch = async (url, options = {}) => {
    // Build full URL if it's a relative path
    const fullUrl = url.startsWith('http') ? url : getApiUrl(url);
    
    // Ensure credentials are included for cookie-based auth
    const fetchOptions = {
        ...options,
        credentials: 'include',
    };

    try {
        const response = await fetch(fullUrl, fetchOptions);
        
        // Check for 401 Unauthorized
        if (response.status === 401) {
            console.warn('401 Unauthorized - Forcing logout');
            handleUnauthorized();
            // Return a rejected promise to stop further processing
            throw new Error('Unauthorized - Session expired');
        }
        
        return response;
    } catch (error) {
        // Re-throw network errors
        throw error;
    }
};

/**
 * Convenience method for GET requests
 */
export const apiGet = async (url, options = {}) => {
    return apiFetch(url, {
        ...options,
        method: 'GET',
    });
};

/**
 * Convenience method for POST requests
 */
export const apiPost = async (url, data = null, options = {}) => {
    const fetchOptions = {
        ...options,
        method: 'POST',
    };

    if (data) {
        if (data instanceof FormData) {
            fetchOptions.body = data;
        } else {
            fetchOptions.headers = {
                'Content-Type': 'application/json',
                ...options.headers,
            };
            fetchOptions.body = JSON.stringify(data);
        }
    }

    return apiFetch(url, fetchOptions);
};

/**
 * Convenience method for PUT requests
 */
export const apiPut = async (url, data = null, options = {}) => {
    const fetchOptions = {
        ...options,
        method: 'PUT',
        headers: {
            'Content-Type': 'application/json',
            ...options.headers,
        },
    };

    if (data) {
        fetchOptions.body = JSON.stringify(data);
    }

    return apiFetch(url, fetchOptions);
};

/**
 * Convenience method for DELETE requests
 */
export const apiDelete = async (url, options = {}) => {
    return apiFetch(url, {
        ...options,
        method: 'DELETE',
    });
};

export default {
    apiFetch,
    apiGet,
    apiPost,
    apiPut,
    apiDelete,
};


