const GENERIC_PLAYBOOK = [
  {
    title: 'Validasi kejadian',
    detail: 'Periksa sumber, waktu, target, dan evidence untuk memastikan insiden bukan false positive.',
  },
  {
    title: 'Amankan bukti',
    detail: 'Simpan log dan timeline sebelum mengubah proses, akun, firewall, atau konfigurasi layanan.',
  },
  {
    title: 'Batasi dampak',
    detail: 'Lakukan containment melalui prosedur infrastruktur yang disetujui dan hindari tindakan balasan.',
  },
  {
    title: 'Pulihkan dan pantau',
    detail: 'Tutup celah, pulihkan layanan secara bertahap, lalu pastikan aktivitas tidak berulang.',
  },
]

export function incidentResponsePlaybook(incident) {
  if (!incident) return GENERIC_PLAYBOOK

  const playbooks = {
    ssh_brute_force: [
      {
        title: 'Pastikan sumber bukan administrator',
        detail: `Verifikasi apakah ${incident.source_ip || 'IP sumber'} merupakan alamat tepercaya atau bagian dari pengujian resmi.`,
      },
      {
        title: 'Cari autentikasi yang berhasil',
        detail: 'Periksa login SSH setelah rangkaian kegagalan. Login berhasil yang tidak dikenal menaikkan insiden menjadi kemungkinan kompromi.',
      },
      {
        title: 'Batasi akses SSH',
        detail: 'Jika sumber tidak dikenal, blokir sementara melalui prosedur firewall/Fail2ban dan tinjau akun atau key yang menjadi target.',
      },
      {
        title: 'Perkuat dan pantau',
        detail: 'Gunakan key-only authentication, batasi sumber SSH, dan pantau percobaan lanjutan sebelum menutup insiden.',
      },
    ],
    mikrotik_login_brute_force: [
      {
        title: 'Verifikasi sumber administrator',
        detail: `Pastikan ${incident.source_ip || 'IP sumber'} bukan alamat pengelolaan tepercaya atau pengujian resmi.`,
      },
      {
        title: 'Tinjau akun dan layanan RouterOS',
        detail: 'Periksa user yang ditargetkan, layanan Winbox/SSH/API yang aktif, serta login berhasil pada waktu yang sama.',
      },
      {
        title: 'Batasi jalur manajemen',
        detail: 'Batasi layanan pengelolaan ke subnet atau VPN administrator melalui prosedur RouterOS yang disetujui.',
      },
      {
        title: 'Rotasi akses bila perlu',
        detail: 'Jika ada login yang tidak sah, cabut sesi terkait dan rotasi credential dari perangkat yang bersih.',
      },
    ],
    mikrotik_port_scan: [
      {
        title: 'Validasi pola pemindaian',
        detail: 'Pastikan sumber bukan scanner internal atau pengujian jaringan yang telah diotorisasi.',
      },
      {
        title: 'Tinjau layanan yang dituju',
        detail: 'Bandingkan port tujuan dengan IP services dan port-forward RouterOS yang memang diperlukan.',
      },
      {
        title: 'Pertahankan evidence firewall',
        detail: 'Simpan log drop, interface masuk, protokol, dan rentang waktu sebelum mengubah rules.',
      },
      {
        title: 'Terapkan kontrol terukur',
        detail: 'Gunakan address-list, rate limit, atau blokir sementara dengan TTL dan rollback setelah sumber dipastikan tidak sah.',
      },
    ],
    mikrotik_firewall_flood: [
      {
        title: 'Validasi volume dan dampak',
        detail: 'Periksa laju drop, connection tracking, CPU, dan interface untuk memastikan router benar-benar tertekan.',
      },
      {
        title: 'Simpan sampel evidence',
        detail: 'Catat sumber, protokol, port tujuan, interface masuk, dan waktu puncak sebelum containment.',
      },
      {
        title: 'Koordinasikan mitigasi',
        detail: 'Jika traffic tidak sah, gunakan rate limit atau mitigasi upstream yang disetujui agar router tidak menjadi bottleneck.',
      },
      {
        title: 'Pantau pemulihan',
        detail: 'Pastikan drop rate dan resource router kembali stabil serta layanan pengguna tetap tersedia.',
      },
    ],
    suspicious_authentication: [
      {
        title: 'Konfirmasi pemilik akses',
        detail: 'Hubungi pemilik akun dan cocokkan waktu, alamat sumber, serta metode autentikasi.',
      },
      {
        title: 'Cabut akses yang dicurigai',
        detail: 'Jika login tidak dapat dijelaskan, cabut sesi/key terkait dan rotasi credential dari perangkat yang bersih.',
      },
      {
        title: 'Periksa aktivitas setelah login',
        detail: 'Tinjau command history, proses, koneksi, akun baru, scheduled task, dan perubahan konfigurasi.',
      },
      {
        title: 'Isolasi jika terkompromi',
        detail: 'Jika ditemukan persistence atau perubahan ilegal, isolasi host dan pulihkan dari baseline yang dipercaya.',
      },
    ],
    suspicious_port_scan: [
      {
        title: 'Validasi pola pemindaian',
        detail: 'Pastikan alamat sumber bukan scanner internal atau pengujian yang telah diotorisasi.',
      },
      {
        title: 'Tinjau permukaan serangan',
        detail: 'Bandingkan port yang dituju dengan layanan yang benar-benar perlu terbuka ke publik.',
      },
      {
        title: 'Batasi sumber bila berulang',
        detail: 'Gunakan rate limit atau blokir sementara melalui firewall yang dikelola, dengan TTL dan jalur rollback.',
      },
      {
        title: 'Cari eksploitasi lanjutan',
        detail: 'Korelasikan sumber yang sama dengan login gagal, probing web, atau insiden lain.',
      },
    ],
    abnormal_cpu_usage: [
      {
        title: 'Identifikasi proses penyebab',
        detail: 'Cocokkan top process dengan deployment, batch job, dan pola beban yang diharapkan.',
      },
      {
        title: 'Simpan snapshot',
        detail: 'Catat proses, koneksi, penggunaan resource, dan waktu kejadian sebelum menghentikan proses.',
      },
      {
        title: 'Batasi proses mencurigakan',
        detail: 'Jika proses tidak sah, isolasi host atau hentikan melalui prosedur administrator setelah bukti diamankan.',
      },
      {
        title: 'Pulihkan kapasitas',
        detail: 'Perbaiki akar masalah dan pastikan CPU kembali stabil selama periode observasi.',
      },
    ],
    critical_service_failure: [
      {
        title: 'Konfirmasi bukan maintenance',
        detail: 'Periksa jadwal perubahan dan siapa yang terakhir mengelola layanan.',
      },
      {
        title: 'Tinjau journal layanan',
        detail: 'Simpan error, exit code, perubahan unit, dan dependency yang gagal.',
      },
      {
        title: 'Periksa integritas konfigurasi',
        detail: 'Bandingkan konfigurasi dengan baseline sebelum melakukan restart.',
      },
      {
        title: 'Pulihkan bertahap',
        detail: 'Restart hanya setelah penyebab dipahami, lalu validasi health check dan pantau kegagalan ulang.',
      },
    ],
    firewall_configuration_change: [
      {
        title: 'Identifikasi perubahan',
        detail: 'Bandingkan rules aktif dengan konfigurasi yang terakhir disetujui.',
      },
      {
        title: 'Konfirmasi pelaksana',
        detail: 'Cocokkan perubahan dengan deployment atau aktivitas administrator yang sah.',
      },
      {
        title: 'Pulihkan aturan bila ilegal',
        detail: 'Gunakan baseline resmi dan pastikan akses administrasi tidak terkunci saat rollback.',
      },
      {
        title: 'Rotasi akses jika perlu',
        detail: 'Jika pelaksana tidak dikenal, tinjau akun privileged dan rotasi credential terkait.',
      },
    ],
    sudo_auth_failure: [
      {
        title: 'Identifikasi akun lokal',
        detail: 'Pastikan kegagalan berasal dari pengguna yang dikenal dan bukan proses otomatis yang salah konfigurasi.',
      },
      {
        title: 'Tinjau sesi pengguna',
        detail: 'Korelasikan terminal, login SSH, command history, dan waktu kegagalan sudo.',
      },
      {
        title: 'Batasi akun jika mencurigakan',
        detail: 'Kunci atau cabut sesi akun melalui prosedur administrator jika aktivitas tidak dapat dijelaskan.',
      },
      {
        title: 'Periksa privilege',
        detail: 'Tinjau sudoers dan kelompok privileged, lalu pantau percobaan lanjutan.',
      },
    ],
    sensitive_web_path_scan: [
      {
        title: 'Pastikan file sensitif tidak terekspos',
        detail: 'Uji bahwa .env, .git, panel admin, dan path framework tidak dapat diunduh.',
      },
      {
        title: 'Tinjau respons aplikasi',
        detail: 'Periksa status HTTP dan ukuran respons untuk memastikan scanner tidak memperoleh data.',
      },
      {
        title: 'Batasi probing berulang',
        detail: 'Gunakan rate limit/WAF atau blokir sementara jika sumber terus melakukan probing.',
      },
      {
        title: 'Patch dan pantau',
        detail: 'Perbarui komponen rentan dan korelasikan sumber dengan eksploitasi atau autentikasi berikutnya.',
      },
    ],
  }

  return playbooks[incident.incident_type] || GENERIC_PLAYBOOK
}
