/* =========================================================
   FE-01 — Toast notifikasi flash() auto-dismiss
   - Menutup toast otomatis setelah 4,5 detik (sinkron dengan
     animasi progress bar di frontend-polish.css).
   - Tombol tutup manual; jeda saat hover/fokus.
   - Pesan dinamis selalu ditulis dengan textContent (aman DOM XSS).
   ========================================================= */
(function () {
    'use strict';

    var TOAST_DURATION = 4500;
    var HIDE_DURATION = 300;

    function dismissToast(toast) {
        if (!toast || toast.classList.contains('is-hiding')) return;
        toast.classList.add('is-hiding');
        window.setTimeout(function () {
            toast.remove();
        }, HIDE_DURATION);
    }

    function scheduleDismiss(toast) {
        window.clearTimeout(toast._toastTimer);
        toast._toastTimer = window.setTimeout(function () {
            dismissToast(toast);
        }, TOAST_DURATION);
    }

    function initToast(toast) {
        scheduleDismiss(toast);

        toast.addEventListener('mouseenter', function () {
            window.clearTimeout(toast._toastTimer);
        });
        toast.addEventListener('mouseleave', function () {
            scheduleDismiss(toast);
        });
        toast.addEventListener('focusin', function () {
            window.clearTimeout(toast._toastTimer);
        });
        toast.addEventListener('focusout', function () {
            scheduleDismiss(toast);
        });

        var closeBtn = toast.querySelector('[data-toast-close]');
        if (closeBtn) {
            closeBtn.addEventListener('click', function () {
                window.clearTimeout(toast._toastTimer);
                dismissToast(toast);
            });
        }
    }

    // API kecil untuk task berikutnya (mis. pesan validasi klien):
    // window.showToastMessage('Pesan', 'error' | 'success' | 'warning' | 'info')
    window.showToastMessage = function (message, category) {
        var stack = document.querySelector('.toast-stack');
        if (!stack) {
            stack = document.createElement('div');
            stack.className = 'toast-stack';
            stack.setAttribute('role', 'status');
            stack.setAttribute('aria-live', 'polite');
            document.body.appendChild(stack);
        }

        var validCategories = ['success', 'error', 'danger', 'warning', 'info'];
        var cat = validCategories.indexOf(category) >= 0 ? category : 'info';

        var toast = document.createElement('div');
        toast.className = 'toast-message flash-message flash-' + cat;
        toast.setAttribute('data-toast', '');

        var text = document.createElement('span');
        text.className = 'toast-text';
        text.textContent = message;

        var closeBtn = document.createElement('button');
        closeBtn.type = 'button';
        closeBtn.className = 'toast-close';
        closeBtn.setAttribute('data-toast-close', '');
        closeBtn.setAttribute('aria-label', 'Tutup notifikasi');
        closeBtn.textContent = '×';

        var progress = document.createElement('span');
        progress.className = 'toast-progress';
        progress.setAttribute('aria-hidden', 'true');

        toast.appendChild(text);
        toast.appendChild(closeBtn);
        toast.appendChild(progress);
        stack.appendChild(toast);

        initToast(toast);
        return toast;
    };

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('[data-toast]').forEach(initToast);
    });

    /* =========================================================
       FE-02 — Modal konfirmasi hapus (pengganti confirm())
       Form bertanda .js-confirm-form dicegat submit-nya:
       Batal -> modal tertutup, form tidak terkirim.
       Ya, Hapus -> form asli dikirim (action/method/CSRF utuh).
       Judul & pesan dibaca dari data-confirm-* dan ditulis
       dengan textContent (aman DOM XSS).
       ========================================================= */
    function initConfirmModal() {
        var modal = document.getElementById('confirmDeleteModal');
        if (!modal) return;

        var titleEl = document.getElementById('confirmDeleteTitle');
        var messageEl = document.getElementById('confirmDeleteMessage');
        var cancelBtn = document.getElementById('confirmDeleteCancel');
        var approveBtn = document.getElementById('confirmDeleteApprove');
        var pendingForm = null;

        function openConfirm(form) {
            pendingForm = form;
            if (titleEl) {
                titleEl.textContent = form.dataset.confirmTitle || 'Hapus Data?';
            }
            if (messageEl) {
                messageEl.textContent =
                    form.dataset.confirmMessage ||
                    'Data ini akan dihapus permanen dan tidak dapat dikembalikan.';
            }
            modal.hidden = false;
            // Paksa reflow agar transisi .show di style.css berjalan.
            void modal.offsetWidth;
            modal.classList.add('show');
            modal.setAttribute('aria-hidden', 'false');
            if (cancelBtn) cancelBtn.focus();
        }

        function closeConfirm() {
            modal.classList.remove('show');
            modal.setAttribute('aria-hidden', 'true');
            window.setTimeout(function () {
                modal.hidden = true;
            }, 250);
            pendingForm = null;
        }

        document.querySelectorAll('form.js-confirm-form').forEach(function (form) {
            form.addEventListener('submit', function (event) {
                event.preventDefault();
                openConfirm(form);
            });
        });

        if (cancelBtn) {
            cancelBtn.addEventListener('click', closeConfirm);
        }

        if (approveBtn) {
            approveBtn.addEventListener('click', function () {
                var form = pendingForm;
                closeConfirm();
                if (form) {
                    form.submit();
                }
            });
        }

        modal.addEventListener('click', function (event) {
            if (event.target === modal) {
                closeConfirm();
            }
        });

        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && !modal.hidden && modal.classList.contains('show')) {
                closeConfirm();
            }
        });
    }

    document.addEventListener('DOMContentLoaded', initConfirmModal);

    /* =========================================================
       FE-03 — Pratinjau langsung foto profil (halaman Profile)
       Saat file gambar dipilih: tampilkan preview bulat dan
       nama file; perbarui foto yang sedang tampil bila ada.
       File non-JPG/PNG ditolak dengan toast error.
       ========================================================= */
    function initProfilePhotoPreview() {
        var input = document.getElementById('fotoProfilInput') ||
            document.querySelector('input[name="foto_profil"]');
        var wrap = document.getElementById('profilePhotoPreviewWrap');
        var preview = document.getElementById('profilePhotoPreview');
        var fileNameEl = document.getElementById('profilePhotoPreviewName');
        if (!input || !wrap || !preview) return;

        // FE-05: bila file foto gagal dimuat (mis. berkas hilang),
        // sembunyikan <img>-nya agar fallback inisial/ikon tampil.
        document.addEventListener('error', function (event) {
            var target = event.target;
            if (
                target &&
                target.classList &&
                (target.classList.contains('js-profile-photo') ||
                    target.classList.contains('topbar-avatar-img') ||
                    target.classList.contains('profile-avatar-img'))
            ) {
                target.classList.add('is-photo-hidden');
            }
        }, true);

        var allowedTypes = ['image/jpeg', 'image/png'];

        function isAllowed(file) {
            if (allowedTypes.indexOf(file.type) >= 0) return true;
            return /\.(jpe?g|png)$/i.test(file.name || '');
        }

        function hidePreview() {
            wrap.hidden = true;
            preview.removeAttribute('src');
            if (preview._objectUrl) {
                URL.revokeObjectURL(preview._objectUrl);
                preview._objectUrl = null;
            }
        }

        input.addEventListener('change', function () {
            var file = input.files && input.files[0];
            if (!file) {
                hidePreview();
                return;
            }

            if (!isAllowed(file)) {
                input.value = '';
                hidePreview();
                if (typeof window.showToastMessage === 'function') {
                    window.showToastMessage(
                        'Format foto harus JPG, JPEG, atau PNG.',
                        'error'
                    );
                }
                return;
            }

            if (preview._objectUrl) {
                URL.revokeObjectURL(preview._objectUrl);
            }
            preview._objectUrl = URL.createObjectURL(file);
            preview.src = preview._objectUrl;
            wrap.hidden = false;
            if (fileNameEl) {
                fileNameEl.textContent = file.name;
            }

            // FE-05: memilih file baru membatalkan centang hapus dan
            // memperbarui SEMUA spot foto profil sekaligus (avatar
            // kartu kiri, topbar, dan foto saat ini di form edit).
            var hapusCheckbox = document.getElementById('hapusFotoCheckbox');
            if (hapusCheckbox) {
                hapusCheckbox.checked = false;
            }
            var currentWrap = document.getElementById('profilePhotoCurrentWrap');
            if (currentWrap) {
                currentWrap.hidden = false;
            }
            document.querySelectorAll('.js-profile-photo').forEach(function (img) {
                img.src = preview._objectUrl;
                img.classList.remove('is-photo-hidden');
            });
        });

        // FE-05: centang "Hapus foto" menyembunyikan semua spot foto
        // (fallback inisial/ikon tampil lagi); hilangkan centang
        // untuk mengembalikannya sebelum formulir disimpan.
        var hapusFotoCheckbox = document.getElementById('hapusFotoCheckbox');
        if (hapusFotoCheckbox) {
            hapusFotoCheckbox.addEventListener('change', function () {
                var currentWrap = document.getElementById('profilePhotoCurrentWrap');
                if (hapusFotoCheckbox.checked) {
                    hidePreview();
                    if (currentWrap) currentWrap.hidden = true;
                    document.querySelectorAll('.js-profile-photo').forEach(function (img) {
                        img.classList.add('is-photo-hidden');
                    });
                } else {
                    if (currentWrap) currentWrap.hidden = false;
                    document.querySelectorAll('.js-profile-photo').forEach(function (img) {
                        img.classList.remove('is-photo-hidden');
                    });
                }
            });
        }
    }

    document.addEventListener('DOMContentLoaded', initProfilePhotoPreview);
})();
