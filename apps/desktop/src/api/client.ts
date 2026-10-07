import axios from 'axios'

export const apiClient = axios.create({
  baseURL: 'http://127.0.0.1:8710/api',
  timeout: 30000
})

