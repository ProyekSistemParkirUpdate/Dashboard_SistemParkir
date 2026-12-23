
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 1. ELEMENT HTML
    // ==========================================
    const btnCSV = document.getElementById("btnCSV");
    const btnPDF = document.getElementById("btnPDF");
    const bulanInput = document.getElementById("bulan");
    const tahunInput = document.getElementById("tahun");

    // Default periode adalah bulan/tahun saat ini.
    const tanggalSekarang = new Date();
    if (bulanInput) bulanInput.value = String(tanggalSekarang.getMonth() + 1);
    if (tahunInput) tahunInput.value = String(tanggalSekarang.getFullYear());

    // ==========================================
    // 2. TOAST NOTIFICATION
    // ==========================================
    function showToast(type, title, message, duration = 4000) {
        const container = document.getElementById("toastContainer");

        if (!container) return;

        const icons = {
            success: "✓",
            error: "✕",
            warning: "!",
            info: "i"
        };

        const toast = document.createElement("div");
        toast.className = `toast ${type}`;

        const icon = document.createElement("div");
        icon.className = "toast-icon";
        icon.textContent = icons[type] || "i";

        const content = document.createElement("div");
        content.className = "toast-content";

        const heading = document.createElement("div");
        heading.className = "toast-title";
        heading.textContent = title;

        const description = document.createElement("div");
        description.className = "toast-message";
        description.textContent = message;

        const close = document.createElement("button");
        close.className = "toast-close";
        close.type = "button";
        close.textContent = "×";
        close.setAttribute("aria-label", "Tutup notifikasi");

        content.appendChild(heading);
        content.appendChild(description);

        toast.appendChild(icon);
        toast.appendChild(content);
        toast.appendChild(close);

        container.appendChild(toast);

        let timeout;

        function removeToast() {
            clearTimeout(timeout);

            if (!toast.isConnected) return;

            toast.classList.add("hide");

            setTimeout(() => toast.remove(), 250);
        }

        close.addEventListener("click", removeToast);

        if (duration > 0) {
            timeout = setTimeout(removeToast, duration);
        }
    }

    // ==========================================
    // 3. MODAL KONFIRMASI
    // ==========================================
    function showConfirm(title, message, approveText = "Lanjutkan") {
        return new Promise((resolve) => {

            const oldModal = document.getElementById("confirmOverlay");
            if (oldModal) oldModal.remove();

            const overlay = document.createElement("div");
            overlay.id = "confirmOverlay";
            overlay.className = "confirm-overlay";

            const modal = document.createElement("div");
            modal.className = "confirm-modal";

            const icon = document.createElement("div");
            icon.className = "confirm-icon";
            icon.textContent = "↓";

            const heading = document.createElement("div");
            heading.className = "confirm-title";
            heading.textContent = title;

            const description = document.createElement("div");
            description.className = "confirm-message";
            description.textContent = message;

            const actions = document.createElement("div");
            actions.className = "confirm-actions";

            const cancelButton = document.createElement("button");
            cancelButton.className = "confirm-btn cancel";
            cancelButton.type = "button";
            cancelButton.textContent = "Batalkan";

            const approveButton = document.createElement("button");
            approveButton.className = "confirm-btn approve";
            approveButton.type = "button";
            approveButton.textContent = approveText;

            actions.appendChild(cancelButton);
            actions.appendChild(approveButton);

            modal.appendChild(icon);
            modal.appendChild(heading);
            modal.appendChild(description);
            modal.appendChild(actions);

            overlay.appendChild(modal);
            document.body.appendChild(overlay);

            let completed = false;

            function closeModal(approved) {
                if (completed) return;

                completed = true;
                overlay.classList.remove("show");

                setTimeout(() => {
                    overlay.remove();
                    resolve(approved);
                }, 200);
            }

            approveButton.addEventListener("click", () => {
                closeModal(true);
            });

            cancelButton.addEventListener("click", () => {
                closeModal(false);
            });

            overlay.addEventListener("click", (event) => {
                if (event.target === overlay) {
                    closeModal(false);
                }
            });

            function handleEscape(event) {
                if (event.key === "Escape" && !completed) {
                    closeModal(false);
                }
            }

            document.addEventListener("keydown", handleEscape, { once: true });

            requestAnimationFrame(() => {
                overlay.classList.add("show");
            });
        });
    }

    // ==========================================
    // 4. VALIDASI PERIODE
    // ==========================================
    function getPeriode() {

        if (!bulanInput || !tahunInput) {
            showToast(
                "error",
                "Elemen Tidak Ditemukan",
                "Input bulan atau tahun tidak ditemukan."
            );
            return null;
        }

        const bulan = bulanInput.value;
        const tahun = tahunInput.value.trim();

        if (!bulan || !/^\d{4}$/.test(tahun)) {
            showToast(
                "warning",
                "Data Belum Lengkap",
                "Silakan pilih bulan dan isi tahun dengan benar."
            );
            return null;
        }

        const bulanAngka = Number(bulan);
        const tahunAngka = Number(tahun);

        if (
            bulanAngka < 1 ||
            bulanAngka > 12 ||
            tahunAngka < 2020 ||
            tahunAngka > 2100
        ) {
            showToast(
                "warning",
                "Periode Tidak Valid",
                "Pastikan bulan dan tahun sudah benar."
            );
            return null;
        }

        const namaBulan = [
            "Januari", "Februari", "Maret", "April",
            "Mei", "Juni", "Juli", "Agustus",
            "September", "Oktober", "November", "Desember"
        ];

        return {
            bulan: String(bulanAngka).padStart(2, "0"),
            tahun: String(tahunAngka),
            namaBulan: namaBulan[bulanAngka - 1]
        };
    }

    // ==========================================
    // 5. DOWNLOAD FILE
    // ==========================================
    async function downloadFile(url, format, filename, button) {

        const originalHTML = button.innerHTML;

        try {

            button.disabled = true;
            button.innerHTML = "Memproses...";

            showToast(
                "info",
                "Sedang Memproses",
                `Sedang menyiapkan laporan ${format}...`,
                0
            );

            const response = await fetch(url, {
                method: "GET",
                credentials: "same-origin"
            });

            if (!response.ok) {
                const errorText = await response.text();

                console.error("Format:", format);
                console.error("HTTP Status:", response.status);
                console.error("Error Flask:", errorText);

                throw new Error(
                    `Gagal mengunduh laporan ${format}. HTTP ${response.status}`
                );
            }

            const contentType =
                response.headers.get("Content-Type") || "";

            if (format === "CSV" && !contentType.includes("csv")) {
                throw new Error("Format respons bukan CSV.");
            }

            if (format === "PDF" && !contentType.includes("pdf")) {
                throw new Error("Format respons bukan PDF.");
            }

            const blob = await response.blob();

            if (blob.size === 0) {
                throw new Error("File laporan kosong.");
            }

            const downloadUrl = window.URL.createObjectURL(blob);

            const link = document.createElement("a");
            link.href = downloadUrl;
            link.download = filename;

            document.body.appendChild(link);
            link.click();
            link.remove();

            setTimeout(() => {
                window.URL.revokeObjectURL(downloadUrl);
            }, 1000);

            showToast(
                "success",
                "Unduhan Berhasil",
                `Laporan ${format} ${filename} berhasil disiapkan.`,
                5000
            );

        } catch (error) {

            console.error(`Kesalahan download ${format}:`, error);

            showToast(
                "error",
                "Unduhan Gagal",
                error.message,
                6000
            );

        } finally {

            button.disabled = false;
            button.innerHTML = originalHTML;
        }
    }

    // ==========================================
    // 6. DOWNLOAD CSV
    // ==========================================
    if (btnCSV) {

        btnCSV.addEventListener("click", async function () {

            const periode = getPeriode();
            if (!periode) return;

            const disetujui = await showConfirm(
                "Konfirmasi Unduh CSV",
                `Apakah Anda yakin ingin mengunduh laporan parkir periode ${periode.namaBulan} ${periode.tahun} dalam format CSV?`,
                "Ya, Unduh CSV"
            );

            if (!disetujui) {
                showToast(
                    "info",
                    "Unduhan Dibatalkan",
                    "Proses unduh laporan CSV dibatalkan."
                );
                return;
            }

            const startDate =
                `${periode.tahun}-${periode.bulan}-01`;

            const lastDay = new Date(
                Number(periode.tahun),
                Number(periode.bulan),
                0
            ).getDate();

            const endDate =
                `${periode.tahun}-${periode.bulan}-${String(lastDay).padStart(2, "0")}`;

            const params = new URLSearchParams({
                start_date: startDate,
                end_date: endDate
            });

            const url =
                `${window.location.origin}/api/v1/riwayat/export?${params.toString()}`;

            await downloadFile(
                url,
                "CSV",
                `laporan_parkir_${periode.tahun}_${periode.bulan}.csv`,
                btnCSV
            );
        });
    }

    // ==========================================
    // 7. DOWNLOAD PDF
    // ==========================================
    if (btnPDF) {

        btnPDF.addEventListener("click", async function () {

            const periode = getPeriode();
            if (!periode) return;

            const disetujui = await showConfirm(
                "Konfirmasi Unduh PDF",
                `Apakah Anda yakin ingin mengunduh laporan parkir periode ${periode.namaBulan} ${periode.tahun} dalam format PDF?`,
                "Ya, Unduh PDF"
            );

            if (!disetujui) {
                showToast(
                    "info",
                    "Unduhan Dibatalkan",
                    "Proses unduh laporan PDF dibatalkan."
                );
                return;
            }

            const params = new URLSearchParams({
                bulan: periode.bulan,
                tahun: periode.tahun
            });

            const url =
                `${window.location.origin}/api/v1/laporan-bulanan/pdf?${params.toString()}`;

            await downloadFile(
                url,
                "PDF",
                `laporan_parkir_${periode.tahun}_${periode.bulan}.pdf`,
                btnPDF
            );
        });
    }

    console.log("Laporan Bulanan JS berhasil dimuat.");
});
