// The web panel's markup: the "Ask Sofia" field, the board of cards under it, and a drawer that opens on a card: the
// project's header, then three tabs: Details, Brief, and Creatives (its banners and the chat with Sofia).
// (The local panel in plugins/sofia/app/sofia/web.py keeps its own, older layout.) lib/panel-client.ts drives it.
const LOGO = `<svg viewBox="0 0 267 44" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SofiaPulse"><path d="M34.0611 27.3736C34.0611 33.0697 28.4462 37.7239 21.9119 37.7239H3.51771C1.21391 37.7239 -0.289233 35.6097 0.743859 33.8062L4.77288 26.7925C3.33672 25.9087 2.14898 24.6933 1.31602 23.255C0.483059 21.8168 0.0308887 20.2006 0 18.5513C0 12.8602 5.61487 8.20605 12.1492 8.20605H30.5434C32.8523 8.20605 34.3503 10.3202 33.3172 12.1187L29.283 19.1325C30.7205 20.0153 31.9095 21.2304 32.7434 22.6688C33.5774 24.1071 34.0301 25.7237 34.0611 27.3736Z" fill-rule="evenodd" clip-rule="evenodd" fill="#824DF1"/><path d="M33.3446 12.1231L29.3103 19.1369C28.7428 18.7664 28.143 18.4446 27.5179 18.175C25.8535 17.4594 24.0543 17.0858 22.2337 17.0778H18.1788C13.4162 17.0778 9.06172 19.4124 6.92322 23.1197L5.09469 26.3009L4.8054 26.8019C3.36788 25.9179 2.17888 24.7018 1.345 23.2627C0.511122 21.8236 0.0583991 20.2063 0.0273438 18.5557C0.0273438 12.8646 5.64221 8.21046 12.1765 8.21046H30.5707C32.859 8.20545 34.3777 10.3196 33.3446 12.1231Z" fill-rule="evenodd" clip-rule="evenodd" fill="#A882F5"/><path d="M29.2823 19.137L28.9982 19.638L27.1645 22.8192C25.0312 26.5265 20.6715 28.8611 15.9141 28.8611H11.885H11.8541C10.0335 28.8525 8.23444 28.4789 6.56981 27.7639C5.94638 27.493 5.34685 27.173 4.77734 26.807L5.06664 26.3061L6.89523 23.1248C9.03374 19.4176 13.3882 17.083 18.1507 17.083H22.2056C24.0262 17.091 25.8255 17.4646 27.4899 18.1802C28.1149 18.4481 28.7146 18.7683 29.2823 19.137Z" fill-rule="evenodd" clip-rule="evenodd" fill="#6945CE"/><path d="M34.0634 27.3782C34.0634 33.0694 28.4536 37.7235 21.9142 37.7235H3.51997C1.21618 37.7235 -0.28697 35.6094 0.746123 33.8058L4.78032 26.7921C5.34982 27.158 5.94935 27.478 6.57278 27.7489C8.23741 28.464 10.0365 28.8375 11.857 28.8461H11.888H15.9171C20.6745 28.8461 25.0341 26.5115 27.1675 22.8043L29.0012 19.6231L29.2853 19.1221C30.7249 20.0063 31.9152 21.2238 32.7493 22.665C33.5833 24.1061 34.0349 25.7258 34.0634 27.3782Z" fill-rule="evenodd" clip-rule="evenodd" fill="#824DF1"/><path d="M54.9752 35.2538C52.9397 35.2622 50.9117 35.0146 48.9419 34.5173C47.3002 34.1516 45.7303 33.5307 44.293 32.6787L46.6278 27.7541C47.9019 28.4534 49.2604 28.9969 50.6724 29.3722C52.1504 29.7943 53.6824 30.0119 55.2231 30.0185C56.8709 30.0185 58.0383 29.8231 58.7253 29.4424C59.0351 29.2972 59.2963 29.0702 59.4791 28.7875C59.6618 28.5048 59.7586 28.1779 59.7584 27.8442C59.7654 27.5812 59.6935 27.3218 59.5514 27.0977C59.4092 26.8735 59.203 26.6943 58.9577 26.5818C58.2963 26.2607 57.5868 26.0425 56.8554 25.9355C55.9876 25.7902 55.0165 25.6399 53.9472 25.4946C52.8774 25.344 51.8169 25.1367 50.7705 24.8734C49.7488 24.6176 48.7646 24.2372 47.8416 23.7412C46.9567 23.2673 46.2158 22.5763 45.6929 21.7373C45.1188 20.7198 44.842 19.5696 44.8922 18.4107C44.874 16.9632 45.358 15.5517 46.2662 14.4029C47.2798 13.1638 48.6255 12.2192 50.1558 11.6726C52.0985 10.9677 54.1618 10.6276 56.2355 10.6706C57.9732 10.6714 59.7054 10.8579 61.401 11.2267C62.9274 11.5267 64.3999 12.0432 65.771 12.7597L63.3484 17.6793C62.2425 17.0531 61.0464 16.5905 59.7997 16.3066C58.6685 16.0487 57.5112 15.9143 56.3492 15.9058C54.7014 15.9058 53.5133 16.1163 52.7799 16.5271C52.4629 16.6694 52.1928 16.894 51.9995 17.1761C51.8062 17.4582 51.6973 17.7867 51.6848 18.1252C51.6798 18.4022 51.7539 18.6751 51.8988 18.9138C52.0438 19.1525 52.2539 19.3477 52.5061 19.4778C53.1746 19.8287 53.9023 20.0611 54.6549 20.1642C55.5382 20.3145 56.5145 20.4598 57.5838 20.6101C58.6476 20.7563 59.7014 20.9637 60.7398 21.2313C61.7522 21.4881 62.7274 21.8668 63.6428 22.3585C64.5277 22.8324 65.2687 23.5234 65.7916 24.3624C66.3644 25.3804 66.6412 26.5302 66.5923 27.6889C66.6084 29.097 66.1251 30.4678 65.2234 31.5715C64.1798 32.7979 62.8122 33.726 61.2667 34.2568C59.2508 34.9623 57.1178 35.3003 54.9752 35.2538Z" fill="currentColor"/><path d="M81.2741 35.2533C78.8634 35.2936 76.481 34.744 74.3472 33.6551C72.8724 32.8485 71.5774 31.766 70.5374 30.4702C69.4973 29.1744 68.7329 27.6913 68.2884 26.1068C67.8439 24.5223 67.7283 22.8679 67.9481 21.2397C68.168 19.6115 68.719 18.0419 69.5692 16.6218C70.7229 14.7779 72.3754 13.2757 74.3472 12.2783C76.4846 11.201 78.8657 10.6586 81.2741 10.7002C83.7059 10.6566 86.1107 11.1988 88.2733 12.2783C90.2535 13.2735 91.9149 14.7756 93.0772 16.6218C94.2555 18.5462 94.8566 20.7514 94.8128 22.9892C94.8584 25.2193 94.257 27.417 93.0772 29.3317C91.9064 31.1723 90.2472 32.6741 88.2733 33.6802C86.1118 34.7621 83.7059 35.3029 81.2741 35.2533ZM81.2741 29.5721C82.4022 29.5957 83.5165 29.3277 84.5025 28.7956C85.4561 28.2549 86.2317 27.4627 86.7392 26.5112C87.328 25.418 87.6196 24.1972 87.5863 22.9642C87.6264 21.7306 87.3344 20.5081 86.7392 19.4172C86.2145 18.4816 85.4332 17.7048 84.4818 17.1729C83.5098 16.6483 82.4121 16.3821 81.2999 16.4014C80.1813 16.3835 79.0773 16.6495 78.0973 17.1729C77.1425 17.7022 76.359 18.4795 75.8349 19.4172C75.2418 20.5089 74.95 21.7308 74.9877 22.9642C74.9569 24.1969 75.2483 25.4171 75.8349 26.5112C76.3474 27.4674 77.1328 28.2605 78.0973 28.7956C79.0667 29.3227 80.163 29.5906 81.2741 29.5721Z" fill="currentColor"/><path d="M95.2695 16.888V11.5625H112.316V16.888H95.2695ZM99.0661 34.9233V10.5255C99.0661 7.80685 99.8892 5.64762 101.535 4.04783C103.181 2.44803 105.528 1.64981 108.576 1.65315C109.576 1.65328 110.574 1.75741 111.551 1.96376C112.425 2.13011 113.26 2.44561 114.02 2.89557L112.145 7.95049C111.737 7.68114 111.289 7.47178 110.818 7.32925C110.315 7.18123 109.793 7.10693 109.268 7.10881C108.829 7.0815 108.39 7.14215 107.977 7.28696C107.563 7.43177 107.185 7.65766 106.866 7.95049C106.305 8.51493 106.022 9.40331 106.019 10.6157V12.83L106.251 15.7608V34.9233H99.0661ZM119.919 7.73005C118.729 7.78216 117.565 7.38535 116.67 6.62288C116.279 6.27115 115.967 5.84486 115.753 5.37073C115.54 4.89659 115.43 4.38482 115.43 3.86748C115.43 3.35014 115.54 2.83837 115.753 2.36423C115.967 1.8901 116.279 1.46381 116.67 1.11208C117.564 0.347762 118.729 -0.0493198 119.919 0.00490468C121.089 -0.0429527 122.236 0.327919 123.142 1.04695C123.548 1.37184 123.873 1.78196 124.091 2.24629C124.309 2.71063 124.416 3.217 124.403 3.72719C124.418 4.26167 124.316 4.79321 124.103 5.28643C123.89 5.77965 123.571 6.22326 123.168 6.5878C122.279 7.36044 121.112 7.76186 119.919 7.70498V7.73005ZM116.35 34.9233V11.0315H123.488V34.8982L116.35 34.9233Z" fill="currentColor"/><path d="M136.293 35.2539C134.607 35.2944 132.934 34.9673 131.396 34.297C130.11 33.7329 129.011 32.8347 128.219 31.7019C127.472 30.6117 127.082 29.3285 127.098 28.0197C127.046 26.6526 127.456 25.3063 128.265 24.1858C129.074 23.0654 130.239 22.232 131.582 21.8126C133.551 21.1572 135.627 20.8566 137.708 20.9258H144.201V24.9337H138.442C136.764 24.9337 135.613 25.1992 134.986 25.7303C134.685 25.975 134.445 26.2821 134.283 26.629C134.121 26.9758 134.042 27.3536 134.051 27.7342C134.038 28.1442 134.13 28.5509 134.317 28.9187C134.504 29.2864 134.782 29.6039 135.125 29.8433C135.981 30.3995 137 30.672 138.028 30.6198C139.172 30.6393 140.301 30.3626 141.298 29.8182C142.266 29.279 142.992 28.4091 143.333 27.3785L144.434 30.6198C143.945 32.0587 142.938 33.2788 141.598 34.0566C139.976 34.9208 138.141 35.3351 136.293 35.2539ZM143.793 34.8982V30.2391L143.333 29.2371V20.8808C143.37 20.2405 143.265 19.6 143.024 19.0028C142.783 18.4055 142.413 17.8653 141.939 17.419C141.009 16.594 139.583 16.1799 137.662 16.1765C136.349 16.1768 135.045 16.3797 133.798 16.7777C132.62 17.1306 131.514 17.6781 130.528 18.3959L128.012 13.5614C129.479 12.56 131.123 11.8297 132.863 11.4072C134.742 10.9217 136.678 10.6758 138.622 10.6758C142.372 10.6758 145.284 11.5341 147.357 13.2508C149.43 14.9675 150.463 17.6394 150.456 21.2665V34.8882L143.793 34.8982Z" fill="currentColor"/><path d="M156.414 43.5002V11.3874H160.624V17.7298L160.35 23.1854L160.805 28.6411V43.5002H156.414ZM169.266 35.1639C167.339 35.1844 165.439 34.7183 163.754 33.8113C162.058 32.8746 160.677 31.4829 159.777 29.8034C158.785 28.0299 158.289 25.8123 158.289 23.1504C158.289 20.4885 158.769 18.2708 159.73 16.4974C160.598 14.8087 161.97 13.4122 163.666 12.4895C165.385 11.5895 167.313 11.1324 169.266 11.1619C171.469 11.1167 173.646 11.635 175.578 12.6648C177.391 13.6533 178.892 15.1009 179.922 16.853C180.973 18.793 181.522 20.9515 181.522 23.1429C181.522 25.3342 180.973 27.4927 179.922 29.4327C178.898 31.1952 177.395 32.6523 175.578 33.6459C173.648 34.681 171.471 35.2045 169.266 35.1639ZM168.904 31.4366C170.365 31.4652 171.809 31.1196 173.088 30.4346C174.326 29.7537 175.34 28.7462 176.012 27.5289C176.751 26.1866 177.121 24.682 177.086 23.1604C177.128 21.6382 176.757 20.1319 176.012 18.7918C175.328 17.5948 174.316 16.6047 173.088 15.9313C171.809 15.2461 170.365 14.9004 168.904 14.9293C167.46 14.9052 166.034 15.2508 164.772 15.9313C163.544 16.6047 162.532 17.5948 161.848 18.7918C161.103 20.1319 160.732 21.6382 160.774 23.1604C160.738 24.682 161.109 26.1866 161.848 27.5289C162.52 28.7462 163.533 29.7537 164.772 30.4346C166.035 31.1148 167.46 31.4604 168.904 31.4366Z" fill="currentColor"/><path d="M195.539 35.1642C193.651 35.2036 191.78 34.8232 190.068 34.0521C188.51 33.3256 187.229 32.138 186.411 30.6604C185.483 28.8844 185.035 26.909 185.11 24.9192V11.3927H189.5V24.4182C189.5 26.7261 190.072 28.4561 191.215 29.6084C192.358 30.7606 193.967 31.3368 196.04 31.3368C197.424 31.3703 198.793 31.058 200.017 30.43C201.147 29.824 202.058 28.8952 202.626 27.7698C203.27 26.4465 203.583 24.9944 203.54 23.5315V11.3877H207.93V34.8987H203.767V28.5563L204.454 30.2396C203.685 31.7839 202.437 33.0559 200.885 33.8767C199.247 34.7469 197.405 35.1904 195.539 35.1642Z" fill="currentColor"/><path d="M213.996 34.8979V1.9834H218.387V34.8979H213.996Z" fill="currentColor"/><path d="M231.422 35.1643C229.479 35.175 227.545 34.9049 225.683 34.3628C224.15 33.9634 222.702 33.3036 221.406 32.4139L223.235 29.0423C224.424 29.7936 225.718 30.3757 227.078 30.7707C228.58 31.2417 230.148 31.4817 231.727 31.4821C233.765 31.4821 235.236 31.2016 236.138 30.6405C236.559 30.4003 236.906 30.0553 237.143 29.6413C237.38 29.2273 237.498 28.7593 237.486 28.2859C237.502 27.9551 237.435 27.6256 237.292 27.3249C237.149 27.0242 236.934 26.7611 236.665 26.5575C236.015 26.1027 235.274 25.7852 234.49 25.6256C233.591 25.4219 232.595 25.2382 231.5 25.0746C230.399 24.9093 229.304 24.7039 228.204 24.4534C227.157 24.2202 226.143 23.8617 225.187 23.3863C224.294 22.9496 223.537 22.291 222.992 21.4775C222.394 20.4939 222.107 19.3617 222.166 18.2212C222.139 16.8803 222.573 15.569 223.4 14.4939C224.308 13.3715 225.521 12.5177 226.902 12.029C228.622 11.4187 230.444 11.1264 232.274 11.1673C233.899 11.1727 235.517 11.3575 237.099 11.7184C238.521 12.005 239.877 12.5398 241.102 13.2965L239.227 16.6681C238.184 15.9825 237.022 15.4852 235.797 15.2002C234.627 14.9377 233.429 14.8049 232.228 14.8045C230.306 14.8045 228.874 15.1067 227.93 15.7112C227.504 15.9448 227.148 16.2829 226.899 16.6917C226.649 17.1006 226.515 17.5658 226.51 18.0408C226.49 18.3913 226.556 18.7413 226.703 19.0619C226.851 19.3825 227.075 19.6645 227.357 19.8844C228.013 20.3564 228.759 20.697 229.552 20.8864C230.538 21.1398 231.539 21.3389 232.548 21.4825C233.648 21.6478 234.743 21.8533 235.844 22.1038C236.88 22.3383 237.886 22.6879 238.84 23.1458C239.721 23.5784 240.476 24.2193 241.035 25.0095C241.642 25.9681 241.935 27.0823 241.877 28.2057C241.908 29.5407 241.454 30.8439 240.596 31.8879C239.637 32.9942 238.388 33.8286 236.98 34.3026C235.196 34.9136 233.313 35.2055 231.422 35.1643Z" fill="currentColor"/><path d="M255.892 35.164C253.513 35.2143 251.161 34.6801 249.052 33.611C247.148 32.6341 245.564 31.1588 244.481 29.3527C243.372 27.4616 242.81 25.3155 242.854 23.1405C242.811 20.9729 243.356 18.8323 244.434 16.9334C245.454 15.1603 246.957 13.6939 248.779 12.6951C250.686 11.6706 252.838 11.1522 255.018 11.1921C257.185 11.1519 259.325 11.6705 261.217 12.6951C263.008 13.6939 264.474 15.1608 265.448 16.9284C266.509 18.8903 267.042 21.0806 266.997 23.2958C266.997 23.4711 266.997 23.6816 266.997 23.917C266.997 24.1525 266.956 24.3729 266.93 24.5833H246.299V21.5223H264.642L262.86 22.5844C262.906 21.19 262.575 19.8081 261.899 18.5766C261.256 17.4228 260.298 16.4626 259.13 15.8011C257.875 15.1469 256.472 14.8045 255.047 14.8045C253.622 14.8045 252.219 15.1469 250.964 15.8011C249.782 16.461 248.815 17.4297 248.174 18.5966C247.488 19.8602 247.143 21.2718 247.172 22.6997V23.4111C247.146 24.8794 247.532 26.3271 248.288 27.5992C249.03 28.8233 250.118 29.8159 251.423 30.4599C252.855 31.1541 254.441 31.4981 256.041 31.4618C257.381 31.4804 258.71 31.2385 259.952 30.7504C261.136 30.2754 262.196 29.5476 263.051 28.6212L265.473 31.3716C264.364 32.6225 262.961 33.5967 261.382 34.2122C259.635 34.8773 257.769 35.2008 255.892 35.164Z" fill="currentColor"/></svg>`;
const PERSON = `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="10" cy="7" r="3.2"/><path d="M3.800 16.500c.8-3 3.200-4.500 6.200-4.500s5.400 1.500 6.200 4.500"/></svg>`;
const BELL = `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 8.5a5 5 0 0 1 10 0c0 4 1.5 5 1.5 5h-13S5 12.5 5 8.500Z"/><path d="M8.3 16.500a2 2 0 0 0 3.4 0"/></svg>`;
const CLIP = `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m16 9.5-6 6a3.5 3.5 0 0 1-5-5l6.5-6.500a2.3 2.3 0 0 1 3.3 3.300L8.3 13.800a1.2 1.2 0 0 1-1.7-1.700l5.6-5.6"/></svg>`;
const SIGNOUT = `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 3.5H5.5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2H8"/><path d="M12.5 6.5 16 10l-3.5 3.5M16 10H8"/></svg>`;
const CLOSE = `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15"/></svg>`;

const UP = `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 15.500V4.500M5 9.500l5-5 5 5"/></svg>`;

// the left menu: Home is the Ask Sofia field, Campaigns the board, Settings the coordinator's model; the other
// sections are not built yet
const ICON = (d: string) => `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const NAV: [string, string, string][] = [
  ["home", "Home", `<path d="M4 10.500 12 4l8 6.500V19a1 1 0 0 1-1 1h-4.500v-5.500h-5V20H5a1 1 0 0 1-1-1Z"/>`],
  ["campaigns", "Campaigns", `<path d="m12 3.500 8.500 4.500L12 12.500 3.500 8Z"/><path d="m3.500 12.200 8.500 4.500 8.500-4.500M3.500 16.200l8.500 4.500 8.500-4.500"/>`],
  ["media", "Media plan", `<circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="4.700"/><circle cx="12" cy="12" r="1.200" fill="currentColor"/>`],
  ["inventory", "Inventory curation", `<rect x="4" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.500"/>`],
  ["reports", "Reports", `<rect x="4" y="13" width="4" height="7" rx="1.200"/><rect x="10" y="9" width="4" height="11" rx="1.200"/><rect x="16" y="4" width="4" height="16" rx="1.200"/>`],
  ["eagle", "Eagle View", `<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12Z"/><circle cx="12" cy="12" r="3"/>`],
  ["newsletter", "Newsletter", `<path d="M4 6.500A1.500 1.500 0 0 1 5.500 5h9A1.500 1.500 0 0 1 16 6.500V19H5.500A1.500 1.500 0 0 1 4 17.500Z"/><path d="M16 9.500h2.500A1.500 1.500 0 0 1 20 11v6a2 2 0 0 1-2 2h-2M7.200 9h5.600M7.200 12.300h5.600M7.200 15.600h3"/>`],
  ["settings", "Settings", `<circle cx="12" cy="12" r="6.200"/><circle cx="12" cy="12" r="2.400"/><path d="M12 2.800v3M12 18.200v3M2.800 12h3M18.200 12h3M5.500 5.500l2.100 2.100M16.400 16.400l2.100 2.100M5.500 18.500l2.100-2.100M16.400 7.600l2.100-2.100"/>`],
];
const SIDE = `<nav class="side" id="side" aria-label="Sections">${NAV.map(([key, label, d]) =>
  `<button type="button" data-nav="${key}"${key === "home" || key === "campaigns" || key === "settings" ? "" : ` class="later" title="${label}: not connected yet"`}>${ICON(d)}<span>${label}</span></button>`).join("")}</nav>`;

export const MARKUP = `<div class="frame">${SIDE}<div class="app home">
  <header class="top">
    <h1 class="logo">${LOGO}<i id="alive"></i></h1>
    <span class="status" id="status"></span>
    <label class="who" id="who" hidden title="Whose tickets to show">${PERSON}<select id="whosel" aria-label="Whose tickets to show"></select></label>
    <div class="controls">
      <div class="seg" title="Auto: Sofia takes new tickets and Rework Needed herself. Manual: she only lists them and starts what you pick.">
        <button data-mode="auto">Auto</button><button data-mode="manual">Manual</button>
      </div>
      <button class="btn" id="pause"></button>
      <button class="btn primary" id="check">Check MRM</button>
      <button class="btn icon" id="bell" aria-label="Notices from Sofia" aria-expanded="false">${BELL}<b id="belln"></b></button>
      <span class="credits" id="credits" hidden></span>
      <span class="avatar" id="me"></span>
      <a class="btn icon quiet" href="/api/auth/signout" title="Sign out" aria-label="Sign out">${SIGNOUT}</a>
    </div>
  </header>
  <div id="banners"></div>
  <section class="ask" id="ask" aria-label="Ask Sofia">
    <form class="askbox" id="askform">
      <textarea id="asktext" rows="2" placeholder="Ask Sofia: a request, a brief, anything about your campaigns…" aria-label="Ask Sofia"></textarea>
      <ul class="filelist" id="askfilelist"></ul>
      <div class="askbar">
        <button type="button" class="btn icon" id="askattach" title="Attach a brief, logo or photos" aria-label="Attach files">${CLIP}</button>
        <input type="file" id="askfiles" multiple hidden>
        <button class="btn primary" id="asksend">Send</button>
      </div>
    </form>
    <div class="asktips">
      <button type="button" id="tiprequest">Create a request</button>
      <button type="button" id="tipcampaigns">How are my campaigns doing?</button>
    </div>
  </section>
  <section class="settings" id="settings" aria-label="Settings">
    <h2>Settings</h2>
    <div class="setrow">
      <div><h3>Coordinator model</h3><p>The model that runs each project's session. It applies from the next run; the agents inside a build keep their own models.</p></div>
      <div class="chips one" id="modelopts" role="radiogroup" aria-label="Coordinator model"></div>
    </div>
    <div class="setrow">
      <div><h3>Sofia on her computer</h3><p>The site updates by itself from GitHub; Sofia is updated and restarted on the computer she runs on.</p></div>
      <div class="chips one"><b id="sofiaver"></b></div>
    </div>
  </section>
  <button type="button" class="tocamp" id="tocamp" aria-controls="board">${UP}<span>My campaigns</span></button>
  <form class="askmini" id="askmini" aria-label="Ask Sofia">
    <input id="minitext" placeholder="Ask Sofia: a request, a brief, anything about your campaigns…" aria-label="Ask Sofia" autocomplete="off">
    <button class="btn primary icon" aria-label="Send" title="Send">${UP}</button>
  </form>
  <main class="board" id="board"></main>
</div></div>
<div class="pop" id="notices" hidden>
  <h2>Notices from Sofia</h2>
  <div class="poplist" id="noticelist"></div>
</div>
<div class="scrim" id="scrim"></div>
<aside class="drawer" id="drawer" aria-hidden="true" aria-label="Project">
  <div class="dhead">
    <div class="dtop"><div class="tags" id="dtags"></div><span class="links" id="dlink"></span><button class="btn icon quiet" id="close" aria-label="Close the project">${CLOSE}</button></div>
    <h2 id="dtitle"></h2>
    <p class="dstatus" id="dstatus"></p>
    <div class="dacts" id="dacts"></div>
  </div>
  <nav class="dtabs" id="dtabs" role="tablist" aria-label="Project">
    <button type="button" role="tab" data-tab="details" id="tab-details" aria-controls="pane-details">Details</button>
    <button type="button" role="tab" data-tab="brief" id="tab-brief" aria-controls="pane-brief">Brief</button>
    <button type="button" role="tab" data-tab="creatives" id="tab-creatives" aria-controls="pane-creatives">Creatives<b id="dcount"></b></button>
  </nav>
  <section class="dpane details" id="pane-details" role="tabpanel" aria-labelledby="tab-details"></section>
  <section class="dpane brief" id="pane-brief" role="tabpanel" aria-labelledby="tab-brief"></section>
  <section class="dpane creatives" id="pane-creatives" role="tabpanel" aria-labelledby="tab-creatives">
  <section class="stage" id="stage" aria-label="Banners" hidden></section>
  <div class="chat">
  <div class="feed" id="feed"></div>
  <ul class="notes" id="notebox" aria-label="Comments on the banners, not sent yet"></ul>
  <div class="file" id="filebox"></div>
  <div class="compose">
    <button class="btn icon" id="attach" title="Attach a file (PDF, image, document)" aria-label="Attach a file">${CLIP}</button>
    <input type="file" id="fileinput" hidden>
    <textarea id="text" rows="1" placeholder="Revisions or an answer…"></textarea>
    <button class="btn primary" id="send">Send</button>
  </div>
  </div>
  </section>
</aside>
<aside class="modal" id="reqdrawer" role="dialog" aria-modal="true" aria-hidden="true" aria-label="New request">
  <form id="reqform" novalidate>
    <div class="dhead">
      <div class="dtop"><h2 id="reqtitle">New request</h2><button type="button" class="btn icon quiet" id="reqclose" aria-label="Close the form">${CLOSE}</button></div>
      <p class="dnote">Say what you need. Sofia opens a ticket for it and starts on the banners.</p>
    </div>
    <div class="fields">
      <label class="field"><span>Brand</span><input id="rbrand" required autocomplete="off" placeholder="Etihad Airways"></label>
      <label class="field"><span>Agency or client <em>optional</em></span><input id="ragency" autocomplete="off" placeholder="Equativ"></label>
      <label class="field"><span>What do you need?</span><textarea id="rbrief" rows="6" required placeholder="The offer, the audience, the dates, links to the site or to a brief…"></textarea></label>
      <fieldset class="field"><legend>Formats</legend>
        <div class="chips" id="rformats">
          <label><input type="checkbox" value="Display" checked>Display</label>
          <label><input type="checkbox" value="OLV" checked>OLV</label>
          <label><input type="checkbox" value="CTV" checked>CTV</label>
          <label><input type="checkbox" value="DOOH">DOOH</label>
        </div>
      </fieldset>
      <div class="row2">
        <fieldset class="field"><legend>Type</legend>
          <div class="chips one" id="rreason">
            <label><input type="radio" name="rreason" value="rfp" checked>RFP</label>
            <label><input type="radio" name="rreason" value="proactive">Proactive</label>
          </div>
        </fieldset>
        <fieldset class="field"><legend>Priority</legend>
          <div class="chips one" id="rpriority">
            <label><input type="radio" name="rpriority" value="medium" checked>Normal</label>
            <label><input type="radio" name="rpriority" value="high">High</label>
          </div>
        </fieldset>
      </div>
      <label class="field"><span>Due date <em>optional</em></span><input type="date" id="rdue"></label>
      <div class="field"><span>Files <em>optional</em></span>
        <button type="button" class="btn" id="rattach">${CLIP}Attach a brief, logo or photos</button>
        <input type="file" id="rfiles" multiple hidden>
        <ul class="filelist" id="rfilelist"></ul>
      </div>
    </div>
    <div class="reqfoot">
      <p class="preview">Preview of the form: it is not connected to MRM yet, so the request stays a draft in this browser and no ticket is created.</p>
      <div class="reqbtns"><button type="button" class="btn quiet danger" id="rdelete" hidden>Delete draft</button><button class="btn primary" id="rsubmit">Create request</button></div>
    </div>
  </form>
</aside>
<div class="toast" id="toast"></div>
`;
