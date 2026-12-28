import React from 'react';
import ReactDOM from 'react-dom/client';
import { App } from './App';
import { installDataEpoch } from './utils/dataEpoch';
import './styles.css';
import './studio.css';
import './components/workspace/workspace.css';
import './components/focus/Workbench.css';

installDataEpoch();

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
