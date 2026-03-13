// Telegram WebApp Initialization
const tg = window.Telegram.WebApp;
tg.expand();

// Set theme colors based on Telegram
document.documentElement.style.setProperty('--bg-color', tg.themeParams.bg_color || '#0f172a');
document.documentElement.style.setProperty('--text-primary', tg.themeParams.text_color || '#f8fafc');
document.documentElement.style.setProperty('--accent-color', tg.themeParams.button_color || '#38bdf8');

console.log("WebApp initialized for user:", tg.initDataUnsafe.user);
