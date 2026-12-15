/* ==========================================================================
   PWA: service worker registration, offline awareness, install & update UI
   ========================================================================== */
(function () {
    'use strict';

    // Sign-out: wipe every cache before showing the login form, so the next
    // person using this device cannot read the previous user's pages offline.
    // Done with the Cache API directly so it works even if the worker is
    // not yet controlling the page.
    function purgeCachesOnSignOut() {
        const params = new URLSearchParams(window.location.search);
        if (!params.has('signed_out')) return false;
        if (window.caches) {
            caches.keys().then(function (keys) {
                keys.forEach(function (key) { caches.delete(key); });
            }).catch(function () {});
        }
        if (navigator.serviceWorker && navigator.serviceWorker.controller) {
            navigator.serviceWorker.controller.postMessage({ type: 'CLEAR_CACHES' });
        }
        return true;
    }

    purgeCachesOnSignOut();

    if (!('serviceWorker' in navigator)) {
        return;
    }

    const SW_URL = '/service-worker.js';
    let deferredPrompt = null;
    let registration = null;
    let reloading = false;

    // ------------------------------------------------------------------
    // UI helpers
    // ------------------------------------------------------------------
    function el(id) { return document.getElementById(id); }

    function show(elOrId, display) {
        const node = typeof elOrId === 'string' ? el(elOrId) : elOrId;
        if (node) node.classList.remove('d-none');
        if (node && display) node.style.display = display;
    }

    function hide(elOrId) {
        const node = typeof elOrId === 'string' ? el(elOrId) : elOrId;
        if (node) node.classList.add('d-none');
    }

    function toast(message, type) {
        if (window.Swal) {
            window.Swal.fire({
                toast: true,
                position: 'bottom-end',
                showConfirmButton: false,
                timer: 4000,
                timerProgressBar: true,
                icon: type || 'success',
                title: message
            });
            return;
        }
        const bar = el('pwaUpdateBanner');
        if (bar) bar.classList.remove('d-none');
    }

    // ------------------------------------------------------------------
    // Online / offline status
    // ------------------------------------------------------------------
    const statusPill = function (online) {
        const pill = el('pwaConnectionStatus');
        if (!pill) return;
        if (online) {
            pill.classList.add('d-none');
        } else {
            pill.classList.remove('d-none');
        }
    };

    window.addEventListener('online', function () {
        statusPill(true);
        toast('Connexion rétablie', 'success');
    });

    window.addEventListener('offline', function () {
        statusPill(false);
    });

    document.addEventListener('DOMContentLoaded', function () {
        statusPill(navigator.onLine);
        wireInstallButton();
    });

    // ------------------------------------------------------------------
    // Install prompt (Android / desktop Chrome)
    // ------------------------------------------------------------------
    function wireInstallButton() {
        const button = el('pwaInstallBtn');
        const navLink = el('pwaInstallNavLink');
        const trigger = async function (event) {
            event.preventDefault();
            if (!deferredPrompt) {
                // iOS Safari: no install prompt, explain the Share menu instead.
                const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent);
                window.Swal && window.Swal.fire({
                    title: isIOS ? 'Installer sur iPhone / iPad' : 'Installer l’application',
                    html: isIOS
                        ? 'Appuyez sur <b>Partager</b> puis <b>Sur l’écran d’accueil</b>.'
                        : 'Utilisez le menu de votre navigateur &rarr; <b>Installer l’application</b>.',
                    icon: 'info',
                    confirmButtonText: 'Compris'
                });
                return;
            }
            deferredPrompt.prompt();
            const choice = await deferredPrompt.userChoice;
            if (choice && choice.outcome === 'accepted') {
                hide('pwaInstallBtn');
                hide('pwaInstallNavItem');
            }
            deferredPrompt = null;
        };

        if (button) button.addEventListener('click', trigger);
        if (navLink) navLink.addEventListener('click', trigger);
        hide('pwaInstallBanner');
    }

    window.addEventListener('beforeinstallprompt', function (event) {
        event.preventDefault();
        deferredPrompt = event;
        show('pwaInstallNavItem');
        show('pwaInstallBanner');
    });

    window.addEventListener('appinstalled', function () {
        deferredPrompt = null;
        hide('pwaInstallBanner');
        hide('pwaInstallNavItem');
        toast('Application installée', 'success');
    });

    // Hide install affordances when already running as an installed app.
    const standalone = window.matchMedia('(display-mode: standalone)').matches ||
        window.navigator.standalone === true;
    if (standalone) {
        document.addEventListener('DOMContentLoaded', function () {
            hide('pwaInstallBanner');
            hide('pwaInstallNavItem');
        });
    }

    // ------------------------------------------------------------------
    // Offline write guard: never let a form "succeed" while offline
    // ------------------------------------------------------------------
    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (!form || form.dataset.allowOffline === 'true') return;

        if (!navigator.onLine) {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (window.Swal) {
                window.Swal.fire({
                    icon: 'warning',
                    title: 'Pas de connexion',
                    text: 'Cet enregistrement nécessite une connexion internet. Vos saisies sont conservées : réessayez une fois le réseau rétabli.',
                    confirmButtonText: 'Compris'
                });
            } else {
                alert('Pas de connexion : réessayez une fois le réseau rétabli.');
            }
            return;
        }

        // Give slow submissions immediate feedback and stop double submits.
        const submitter = event.submitter;
        if (submitter && submitter.tagName === 'BUTTON' && !submitter.dataset.pwaBusy) {
            submitter.dataset.pwaBusy = '1';
            setTimeout(function () {
                if (submitter.isConnected && !submitter.disabled) {
                    submitter.disabled = true;
                }
            }, 400);
        }
    }, true);

    // ------------------------------------------------------------------
    // Service worker registration + update flow
    // ------------------------------------------------------------------
    navigator.serviceWorker.register(SW_URL, { scope: '/', updateViaCache: 'none' })
        .then(function (reg) {
            registration = reg;

            // An update is already waiting from a previous visit.
            if (reg.waiting && navigator.serviceWorker.controller) {
                showUpdateBanner();
            }

            reg.addEventListener('updatefound', function () {
                const installing = reg.installing;
                if (!installing) return;
                installing.addEventListener('statechange', function () {
                    if (installing.state === 'installed' && navigator.serviceWorker.controller) {
                        showUpdateBanner();
                    }
                });
            });

            // Check for a new version when the app regains focus, at most
            // every 30 minutes.
            let lastCheck = Date.now();
            document.addEventListener('visibilitychange', function () {
                if (document.visibilityState !== 'visible') return;
                if (Date.now() - lastCheck < 30 * 60 * 1000) return;
                lastCheck = Date.now();
                reg.update().catch(function () {});
            });

            if (window.__SW_NO_UPDATE_PROMPT__) return;
        })
        .catch(function () {
            // Registration failures (private mode, unsupported browser) are
            // not actionable for the user; the app keeps working online.
        });

    navigator.serviceWorker.addEventListener('message', function (event) {
        const data = event.data || {};
        if (data.type === 'SW_ACTIVATED' && reloading) {
            window.location.reload();
        }
    });

    function showUpdateBanner() {
        const banner = el('pwaUpdateBanner');
        if (!banner) return;
        banner.classList.remove('d-none');
        const apply = el('pwaUpdateApply');
        if (apply && !apply.dataset.wired) {
            apply.dataset.wired = '1';
            apply.addEventListener('click', function () {
                const waiting = registration && registration.waiting;
                apply.disabled = true;
                apply.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Mise à jour…';
                reloading = true;
                if (waiting) {
                    waiting.postMessage({ type: 'SKIP_WAITING' });
                    // Safety net in case the message is lost.
                    setTimeout(function () { window.location.reload(); }, 3000);
                } else {
                    window.location.reload();
                }
            });
        }
        const dismiss = el('pwaUpdateDismiss');
        if (dismiss) {
            dismiss.addEventListener('click', function () { banner.classList.add('d-none'); }, { once: true });
        }
    }

    // Reload once the new worker takes control (only for update reloads, so a
    // first install never reloads the page under the user).
    let refreshing = false;
    navigator.serviceWorker.addEventListener('controllerchange', function () {
        if (refreshing) return;
        refreshing = true;
        if (reloading) {
            window.location.reload();
        }
    });

    // Pull-to-refresh guard: reloading a POST result is prevented by the
    // browser; nothing to do here, but expose a manual "check for updates".
    window.pwaCheckForUpdate = function () {
        if (registration) return registration.update();
        return Promise.resolve();
    };
})();
