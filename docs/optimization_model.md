# Mô hình tối ưu điều phối và thứ tự tàu hàng tại cảng Baltimore bằng Metaheuristic

Khi sự cố sập cầu làm gián đoạn luồng hàng hải chính vào cảng Baltimore, mỗi tàu hàng đang hướng về cảng cần một quyết định điều phối giữa hai phương án: ở lại vùng neo chờ thông luồng vào Baltimore, hoặc chuyển hướng sang cảng thay thế tại Virginia rồi vận chuyển hàng bằng đường bộ về điểm nhận. Với những tàu ở lại chờ, hệ thống tiếp tục xác định thứ tự ưu tiên đi qua hàng đợi luồng có năng lực thông qua hạn chế theo từng khung thời gian. Phương pháp giải được xây dựng như một khung tối ưu hóa kết hợp giải mã hàng đợi độc lập với bộ tìm kiếm: khung mô hình đảm nhận trọn vẹn việc chuẩn hóa nghiệm, khôi phục tính khả thi, mô phỏng luồng qua cảng và chấm điểm thích nghi, còn thuật toán Metaheuristic chỉ là thành phần sinh nghiệm đưa từ bên ngoài vào, cho phép sử dụng bất kỳ thuật toán Metaheuristic nào mà không làm thay đổi cấu trúc bài toán.

## 1. Ánh xạ tham số từ dữ liệu AIS

Đặt $t = 0$ là thời điểm ra quyết định điều phối trên kỳ mô phỏng $[0, H]$. Vị trí đầu vào của mỗi tàu là điểm AIS hợp lệ gần nhất tại hoặc trước $t = 0$; khoảng cách được tính bằng hải lý, vận tốc tính bằng knot (hải lý trên giờ), và tập tàu hướng về Baltimore được xác định theo tiêu chí chọn mẫu riêng. Các tham số kích thước gồm chiều dài, chiều rộng và mớn nước cũng được trích xuất từ dữ liệu AIS đã làm sạch của tàu đó. Thời điểm tàu $i$ đến vùng chờ Baltimore $a_i$ (đơn vị giờ) được xác định từ khoảng cách mặt cầu Haversine $D_i^{\text{bal}}$ tính từ vị trí đầu vào tại $t = 0$ đến vùng neo và vận tốc hành trình trung bình $v_i > 0$:

$$a_i = \frac{D_i^{\text{bal}}}{v_i} \tag{1}$$

Trong đó, $v_i$ được tính trên các điểm tín hiệu tàu đang di chuyển (hoặc lấy theo vận tốc hành hải giả định mô phỏng của đội tàu nếu trong toàn bộ đoạn quan sát tàu đang thả neo ngoài khơi). Nếu tại thời điểm $t = 0$ tàu đã nằm sẵn trong vùng neo chờ Baltimore thì $D_i^{\text{bal}} = 0$ và $a_i = 0$.

Nếu tàu chuyển hướng ngay sang cảng thay thế Virginia từ vị trí tại $t = 0$, thời điểm tàu $i$ cập cảng Virginia được ký hiệu là $b_i$ và tính theo khoảng cách mặt cầu Haversine $D_i^{\text{alt}}$ từ vị trí tàu tại $t = 0$ tới cảng Virginia:

$$b_i = \frac{D_i^{\text{alt}}}{v_i} \tag{2}$$

Cả hai phương án ở lại Baltimore và chuyển hướng sang Virginia đều phải kết thúc tại cùng một điểm nhận hàng cuối cùng. Trên nhánh Baltimore, sau khi đi qua luồng, tàu cần thời gian làm hàng tại bến $T_i^{\text{port,BAL}}$ và thời gian vận chuyển đường bộ nội địa $T_i^{\text{road,BAL}}$ để tới điểm nhận hàng. Trên nhánh Virginia, sau khi cập cảng tại thời điểm $b_i$, tàu cần thời gian làm hàng tại bến $T_i^{\text{port,VA}}$ và thời gian vận chuyển đường bộ nội địa $T_i^{\text{road,VA}}$ tới cùng điểm nhận hàng đó (trong kịch bản giả định mô phỏng khi xuất phát từ cửa vịnh, thời gian hành hải tới Virginia là $14.0$ giờ và vận chuyển đường bộ là $6.0$ giờ). Ví dụ, tại $t = 0$, nếu một tàu cách vùng chờ Baltimore $5$ giờ và đi thẳng tới Virginia mất $14$ giờ thì tàu dùng suất tiếp nhận tại Virginia ở giờ thứ $14$; nếu làm hàng và chở đường bộ về điểm nhận mất thêm $8$ giờ thì thời điểm giao hàng dùng để tính trễ là giờ thứ $22$.

Trong trường hợp không có dữ liệu tờ khai hàng hóa thực tế, số lô hàng quy đổi $w_i$ của tàu $i$ được ước lượng theo tỷ lệ kích thước tàu so với mức trung bình của đội tàu:

$$w_i = \max\left(1, \left\lfloor w_0 \cdot \frac{\ell_i \cdot \omega_i \cdot h_i}{\bar{\ell} \cdot \bar{\omega} \cdot \bar{h}} \right\rfloor\right) \tag{3}$$

Trong công thức (3), $\ell_i, \omega_i, h_i$ lần lượt là chiều dài, chiều rộng và mớn nước của tàu $i$ (tính trung bình $\bar{\ell}, \bar{\omega}, \bar{h}$ trên tập các tàu có đủ ba thông số này); còn $w_0$ là số lô hàng chuẩn (mức $120$ lô theo giả định mô phỏng). Nếu tàu $i$ bị thiếu bất kỳ thông số nào trong bộ $(\ell_i, \omega_i, h_i)$, thành phần bị thiếu được thay bằng giá trị trung bình tương ứng của đội tàu (khi thiếu cả ba thì $w_i = w_0$). Cách quy đổi này giúp phân hóa trọng số giữa tàu lớn và tàu nhỏ mà vẫn tính được $w_i$ cho mọi tàu trong tập $V$. Thời gian chiếm dụng luồng $p_i$ được xác định theo nhóm kích thước và mớn nước của tàu để bảo đảm khoảng cách an toàn trên đoạn luồng hẹp (lấy theo mức chuẩn giả định mô phỏng của đội tàu nếu khuyết kích thước hoặc mớn nước).

## 2. Tập hợp và tham số hệ thống

Gọi $V = \{1, 2, \dots, n\}$ là tập các tàu hàng (mã loại tàu từ 70 đến 79) hướng về cảng Baltimore trong kỳ lập lịch $[0, H]$. Kỳ mô phỏng được chia thành tập các khung thời gian rời rạc $T = \{1, 2, \dots, |T|\}$, mỗi khung $k < |T|$ ứng với nửa khoảng $[\tau_{k-1}, \tau_k)$ (với $\tau_0 = 0$) và khung cuối cùng $k = |T|$ ứng với đoạn đóng $[\tau_{|T|-1}, H]$ để tránh đếm lặp tàu tại các mốc biên $\tau_k$. Tập con $V_{\text{elig}}$ gồm các tàu đủ điều kiện chuyển sang cảng thay thế Virginia được xác định như sau:

$$V_{\text{elig}} = \left\{i \in V \;\middle|\; h_i \text{ đã ghi nhận},\; h_i \le D_{\max},\; 0 \le b_i \le H\right\} \tag{4}$$

Trong kịch bản chính, các tàu bị thiếu dữ liệu mớn nước được ghi nhận là chưa xác nhận đủ điều kiện chuyển sang Virginia và đặt $x_i = 0$ (với giới hạn mớn nước $D_{\max} = 15.0$ mét theo giả định mô phỏng). Đồng thời, chỉ được phép đặt $x_i = 1$ khi $b_i$ thuộc một khung tiếp nhận hợp lệ trong kỳ $[0, H]$; nếu tàu cập Virginia ngoài kỳ ($b_i > H$), phương án chuyển cảng của tàu đó bị loại ($x_i = 0$) để tránh trường hợp tàu đến ngoài kỳ không thuộc tập khung nào và lọt qua bước kiểm tra hạn ngạch theo khung.

Dựa trực tiếp trên thời điểm cập cảng Virginia $b_i$, tập các tàu $V_k$ dự kiến sử dụng suất tiếp nhận tại Virginia trong khung thời gian $k$ được xác định bởi:

$$V_k = \left\{i \in V_{\text{elig}} \;\middle|\; b_i \in [\tau_{k-1}, \tau_k)\right\} \quad (\text{với } k = |T| \text{ lấy đoạn } [\tau_{|T|-1}, H]) \tag{5}$$

Mỗi tàu $i \in V$ có hạn chót giao hàng $d_i > 0$ (mức $a_i + 54.0$ giờ theo giả định mô phỏng) và mốc mở luồng $T_i^{\text{open}} \ge 0$ ứng với mớn nước $h_i$ (mức mở luồng cơ sở $T_{\text{open}} = 48.0$ giờ theo giả định mô phỏng; nếu tàu thiếu dữ liệu mớn nước thì gán $T_i^{\text{open}}$ theo mốc mở luồng chính an toàn nhất). Vì tàu chỉ có thể vào luồng khi vừa đã tới vùng chờ vừa sau lúc luồng mở, mốc sẵn sàng vào luồng sớm nhất của tàu $i$ được tính theo:

$$r_i = \max\left(a_i,\; T_i^{\text{open}}\right) \tag{6}$$

Về phía hạ tầng, sức chứa tiếp nhận tàu chuyển hướng của cảng Virginia trong khung $k$ là $C_{\text{alt}}(k)$ và trong toàn kỳ là $C_{\text{alt}}$ (mức $10$ suất tàu theo giả định mô phỏng), còn năng lực thông qua tối đa của luồng Baltimore trong khung $k$ là $C_{\text{bal}}(k)$ lượt tàu.

## 3. Biểu diễn nghiệm chuẩn hóa cho mọi thuật toán Metaheuristic

Một phương án điều phối hoàn chỉnh (một cá thể hay nghiệm ứng viên $S$) được mã hóa trực tiếp bằng cặp cấu trúc tổ hợp gồm vectơ quyết định chọn cảng $x$ và hoán vị ưu tiên qua luồng $\pi$:

$$S = (x, \pi), \qquad x = (x_1, x_2, \dots, x_n) \in \{0, 1\}^n, \qquad \pi = (\pi_1, \pi_2, \dots, \pi_n) \in \mathcal{P}(V) \tag{7}$$

Trong đó, $x_i = 1$ nếu tàu $i$ chuyển sang cảng Virginia và $x_i = 0$ nếu tàu $i$ ở lại chờ qua luồng Baltimore; còn $\pi$ là một hoán vị trên tập $V$ biểu diễn thứ tự ưu tiên phục vụ qua luồng.

Để tương thích với cả các thuật toán Metaheuristic hoạt động trên không gian số thực liên tục, khung mô hình định nghĩa thêm phép chiếu chuẩn hóa từ một vectơ số thực đồng nhất trên miền hộp đơn vị $u = (u^{\text{port}}, u^{\text{seq}}) \in [0, 1]^{2n}$ sang cặp $(x, \pi)$:

$$x_i = \mathbb{I}\left(u_i^{\text{port}} \ge 0.5\right) \; (\forall i \in V), \qquad \pi = \operatorname{argsort}\left(u_1^{\text{seq}}, u_2^{\text{seq}}, \dots, u_n^{\text{seq}}\right) \tag{8}$$

Nửa đầu $u^{\text{port}} \in [0, 1]^n$ quyết định lựa chọn chuyển cảng thông qua ngưỡng $0.5$, còn nửa sau $u^{\text{seq}} \in [0, 1]^n$ đóng vai trò khóa thực được sắp xếp tăng dần để sinh hoán vị ưu tiên $\pi$ (nếu hai khóa bằng nhau thì phân định theo chỉ số tàu nhỏ hơn). Các thuật toán Metaheuristic rời rạc có thể thao tác trực tiếp trên $(x, \pi)$ ở công thức (7), trong khi mọi thuật toán Metaheuristic không gian liên tục chỉ cần tìm kiếm trên miền hộp $[0, 1]^{2n}$ và đi qua phép chiếu (8).

Từ cặp $(x, \pi)$, bộ giải mã lọc giữ nguyên thứ tự tương đối của các tàu có $x_i = 0$ trong hoán vị $\pi$ để thu được dãy tàu thực tế xếp hàng qua luồng Baltimore:

$$\sigma(x, \pi) = (i_1, i_2, \dots, i_m), \qquad x_{i_j} = 0 \; (\forall j = 1, \dots, m), \qquad m = n - \sum_{i \in V} x_i \tag{9}$$

## 4. Cơ chế giải mã hàng đợi luồng và thời điểm giao hàng

Bộ giải mã mô phỏng hàng đợi xác định thời điểm vào luồng $s_{i_j}$ tuần tự cho từng tàu $i_j$ ($j = 1, 2, \dots, m$) trong dãy $\sigma(x, \pi)$. Trước hết, tàu thứ $j$ trong hàng đợi chỉ có thể tiếp cận đoạn luồng hạn chế khi bản thân tàu đã sẵn sàng tại mốc $r_{i_j}$ và tàu đi ngay trước nó ($i_{j-1}$) đã ra khỏi đoạn luồng hạn chế. Mốc tiếp cận luồng sớm nhất $e_{i_j}$ được tính đệ quy như sau:

$$e_{i_j} = \max\left(r_{i_j},\; s_{i_{j-1}} + p_{i_{j-1}}\right), \qquad j = 1, 2, \dots, m \tag{10}$$

Với tàu đứng đầu hàng đợi ($j = 1$), quy ước $s_{i_0} + p_{i_0} = 0$ nên $e_{i_1} = r_{i_1}$.

Tiếp theo, xét giới hạn năng lực điều tiết $C_{\text{bal}}(k)$ của từng khung thời gian và yêu cầu tàu phải ra khỏi đoạn luồng trước khi kết thúc kỳ mô phỏng $H$ ($s_{i_j} + p_{i_j} \le H$). Gọi $k(t)$ là khung thời gian chứa thời điểm $t$ và $N_k(j - 1)$ là số tàu đứng trước vị trí $j$ đã bắt đầu vào luồng trong khung $k$. Thời điểm thực tế tàu $i_j$ bắt đầu đi vào luồng Baltimore được xác định bởi:

$$s_{i_j} = \min\left\{t \in [e_{i_j},\; H - p_{i_j}] \;\middle|\; N_{k(t)}(j - 1) < C_{\text{bal}}\big(k(t)\big)\right\} \tag{11}$$

Nếu khung thời gian chứa $e_{i_j}$ vẫn còn hạn ngạch thông qua và $e_{i_j} \le H - p_{i_j}$ thì tàu vào luồng ngay tại $s_{i_j} = e_{i_j}$; nếu khung đó đã đầy hạn ngạch, tàu chờ sang đầu khung thời gian kế tiếp đầu tiên còn suất thông qua sao cho vẫn kịp thoát luồng trước mốc $H$. Khi không còn thời điểm $t$ nào thỏa mãn điều kiện trong công thức (11) tại vị trí tàu thứ $j$ trong hàng đợi $m$ tàu, bộ giải mã dừng ngay tại tàu thứ $j$, trả về trạng thái bất khả thi và ghi nhận số tàu chưa xếp được trong thứ tự này là $m - j + 1$ (nếu xếp xong toàn bộ $m$ tàu thì số tàu chưa xếp được bằng $0$). Ví dụ, nếu kỳ mô phỏng kết thúc ở giờ thứ $4$, một tàu sẵn sàng ở giờ thứ $3$ nhưng cần $2$ giờ để đi qua luồng thì $e_{i_j} = 3 > H - p_{i_j} = 2$, tàu đó không thể xếp vào kỳ và nghiệm bị kết luận là bất khả thi.

Khi toàn bộ $m$ tàu chờ đều xếp được lịch qua luồng hợp lệ trong kỳ $[0, H]$, thời điểm giao hàng thực tế $f_i(x, \pi)$ tại điểm nhận chung của mọi tàu $i \in V$ được xác định theo từng nhánh quyết định:

$$f_i(x, \pi) = \begin{cases} s_i + p_i + T_i^{\text{port,BAL}} + T_i^{\text{road,BAL}}, & x_i = 0, \\ b_i + T_i^{\text{port,VA}} + T_i^{\text{road,VA}}, & x_i = 1 \end{cases} \tag{12}$$

Từ $f_i(x, \pi)$ và hạn chót $d_i$, trạng thái trễ hạn $y_i(x, \pi)$ cùng số giờ vượt hạn $L_i(x, \pi)$ được tính trực tiếp:

$$y_i(x, \pi) = \mathbb{I}\big(f_i(x, \pi) > d_i\big), \qquad L_i(x, \pi) = \max\big(0,\; f_i(x, \pi) - d_i\big), \quad \forall i \in V \tag{13}$$

Trong đó hàm chỉ báo $\mathbb{I}(\cdot)$ nhận giá trị $1$ khi biểu thức bên trong đúng ($f_i > d_i$) và nhận giá trị $0$ khi ngược lại ($f_i \le d_i$). Khi triển khai bằng con trỏ duyệt khung thời gian theo một chiều tăng dần, toàn bộ bước giải mã từ công thức (9) đến (13) cho một cá thể có độ phức tạp thời gian là $O(n + |T|)$; trường hợp đầu vào là vectơ số thực thì tính riêng thêm bước sắp xếp $\operatorname{argsort}$ ở công thức (8) với độ phức tạp $O(n \log n)$.

## 5. Điều kiện khả thi, cơ chế sửa nghiệm và quy tắc so sánh ưu tiên

Tính khả thi của một phương án điều phối $S = (x, \pi)$ được kiểm soát đồng thời ở cả hai phía. Về phía cảng thay thế Virginia, các tàu không thuộc tập $V_{\text{elig}}$ (vượt quá $D_{\max}$, thiếu mớn nước, hoặc cập Virginia ngoài kỳ) bị loại khỏi phương án chuyển cảng, đồng thời số lượng tàu chuyển hướng phải nằm trong hạn ngạch theo từng khung thời gian và toàn kỳ:

$$x_i = 0, \quad \forall i \in V \setminus V_{\text{elig}} \tag{14}$$

$$\sum_{i \in V_k} x_i \le C_{\text{alt}}(k), \quad \forall k \in T \tag{15}$$

$$\sum_{i \in V} x_i \le C_{\text{alt}} \tag{16}$$

Tổng mức độ vi phạm các điều kiện phía Virginia của vectơ $x$ được đo bằng đại lượng $P(x)$:

$$P(x) = \sum_{i \in V \setminus V_{\text{elig}}} x_i + \sum_{k \in T} \max\left(0,\; \sum_{i \in V_k} x_i - C_{\text{alt}}(k)\right) + \max\left(0,\; \sum_{i \in V} x_i - C_{\text{alt}}\right) \tag{17}$$

Khi $P(x) > 0$, toán tử sửa nghiệm tham lam dựa trên chỉ số độ cấp thiết chuyển cảng $g_i$ được kích hoạt để khôi phục tính hợp lệ phía Virginia:

$$g_i = w_i \cdot \max\left(0,\; \big(r_i + p_i + T_i^{\text{port,BAL}} + T_i^{\text{road,BAL}}\big) - d_i\right) \tag{18}$$

Toán tử sửa nghiệm đặt ngay $x_i = 0$ cho mọi $i \notin V_{\text{elig}}$, sau đó xử lý vi phạm theo từng khung giờ trước: khi một khung giờ $k \in T$ vượt hạn ngạch ($\sum_{i \in V_k} x_i > C_{\text{alt}}(k)$), toán tử chỉ loại tàu đang có $x_i = 1$ với chỉ số $g_i$ thấp nhất nằm trong chính khung $V_k$ đó cho tới khi khung $k$ hợp lệ. Sau khi từng khung giờ đều đã hợp lệ, nếu tổng số tàu chuyển cảng vẫn vượt tổng hạn ngạch toàn kỳ ($\sum_{i \in V} x_i > C_{\text{alt}}$) thì toán tử mới xét loại các tàu có $g_i$ thấp nhất trên toàn bộ nhóm đang chuyển cảng cho tới khi $P(x) = 0$. Ví dụ, nếu khung 1 dư một tàu còn khung 2 vừa đủ, việc chỉ xét trong khung 1 giúp tránh bỏ nhầm tàu ở khung 2 làm mất một suất chuyển cảng hợp lệ mà khung 1 vẫn còn vi phạm. Trạng thái $P(x) = 0$ xác nhận các ràng buộc phía Virginia đã được thỏa mãn, còn tính khả thi của phía Baltimore được kiểm tra sau khi giải mã hàng đợi qua công thức (11). Nếu bước sửa nghiệm đưa bất kỳ tàu nào từ Virginia về lại Baltimore, dãy chờ $\sigma(x, \pi)$ đã thay đổi nên bắt buộc phải giải mã lại hàng đợi Baltimore từ đầu.

Với mỗi nghiệm khả thi $(x, \pi)$, bộ giải mã trả về cặp chỉ số đánh giá gồm tổng số lô quy đổi giao trễ $W_{\text{late}}(x, \pi)$ và tổng số giờ trễ $L_{\text{total}}(x, \pi)$:

$$W_{\text{late}}(x, \pi) = \sum_{i \in V} w_i y_i(x, \pi), \qquad L_{\text{total}}(x, \pi) = \sum_{i \in V} L_i(x, \pi) \tag{19}$$

Hệ thống so sánh hai nghiệm ứng viên $S_A$ và $S_B$ theo quy tắc ưu tiên hai cấp thay vì gộp trọng số. Nghiệm khả thi luôn được ưu tiên hơn nghiệm bất khả thi; nếu cả hai nghiệm cùng dừng giải mã ở trạng thái bất khả thi thì ưu tiên nghiệm có số tàu chưa xếp được ($m - j + 1$) nhỏ hơn. Giữa hai nghiệm cùng khả thi, nghiệm $S_A$ được đánh giá tốt hơn nghiệm $S_B$ (ký hiệu $S_A \prec S_B$) khi thỏa mãn:

$$S_A \prec S_B \iff \big(W_{\text{late}}(S_A) < W_{\text{late}}(S_B)\big) \;\lor\; \big(W_{\text{late}}(S_A) = W_{\text{late}}(S_B) \;\land\; L_{\text{total}}(S_A) < L_{\text{total}}(S_B)\big) \tag{20}$$

Theo công thức (20), hệ thống luôn chọn nghiệm có tổng số lô quy đổi giao trễ $W_{\text{late}}$ thấp hơn; chỉ khi hai nghiệm có $W_{\text{late}}$ bằng nhau mới chọn nghiệm có tổng số giờ trễ $L_{\text{total}}$ thấp hơn. Ví dụ, nếu nghiệm A có $10$ lô quy đổi trễ và $30$ giờ trễ, còn nghiệm B có $11$ lô quy đổi trễ và $5$ giờ trễ, theo thứ tự ưu tiên đã đặt hệ thống sẽ chọn nghiệm A.

## 6. Cơ chế ghép nối độc lập với thuật toán Metaheuristic

Khung mô hình vận hành như một bộ đánh giá hộp đen độc lập đối với thuật toán tìm kiếm. Khi đưa bất kỳ thuật toán Metaheuristic nào vào hệ thống, thuật toán đó chỉ cần sinh ra các nghiệm ứng viên dưới dạng vectơ thực $u \in [0, 1]^{2n}$ hoặc cấu trúc $(x, \pi)$ và truyền vào khung mô hình. Với mỗi nghiệm nhận được, khung mô hình tự động thực hiện tuần tự bốn bước: ánh xạ về cặp $(x, \pi)$ nếu đầu vào là vectơ thực (tốn $O(n \log n)$ cho bước $\operatorname{argsort}$), sửa nghiệm phía Virginia theo từng khung giờ rồi toàn kỳ dựa trên chỉ số $g_i$ ở công thức (18) để đạt $P(x) = 0$, cập nhật lại dãy $\sigma(x, \pi)$ và chạy giải mã hàng đợi Baltimore bằng con trỏ duyệt khung một chiều với chi phí $O(n + |T|)$, rồi trả về trạng thái khả thi (kèm số tàu chưa xếp được $m - j + 1$ nếu bất khả thi, hoặc cặp $(W_{\text{late}}, L_{\text{total}})$ nếu khả thi).

Ở chiều ngược lại, thuật toán Metaheuristic chỉ sử dụng trạng thái khả thi và quy tắc so sánh thứ tự ưu tiên ở công thức (20) trên cặp $(W_{\text{late}}, L_{\text{total}})$ làm tín hiệu phản hồi để xếp hạng các cá thể và cập nhật trạng thái tìm kiếm ở vòng lặp kế tiếp, cho tới khi thỏa mãn điều kiện dừng. Trước khi bắt đầu vòng lặp, các phương án cơ sở gồm chờ toàn bộ theo thứ tự đến $a_i$, chuyển cảng theo thứ tự đến trước và ưu tiên theo chỉ số $g_i$ có thể được nạp sẵn vào tập nghiệm ban đầu để làm mốc neo chất lượng. Cách tách biệt hoàn toàn giữa mô hình giải mã bài toán và cơ chế tìm kiếm giúp hệ thống cắm ghép hoặc thay thế bất kỳ thuật toán Metaheuristic nào trên cùng một thước đo đánh giá thống nhất.

## 7. Trích xuất kế hoạch điều phối và chỉ số đánh giá

Từ nghiệm khả thi tốt nhất $S^* = (x^*, \pi^*)$ có cặp giá trị mục tiêu $(W_{\text{late}}^*, L_{\text{total}}^*)$, hệ thống trích xuất nhóm tàu chuyển hướng sang Virginia $V_{\text{divert}} = \{i \in V \mid x_i^* = 1\}$ và nhóm tàu ở lại chờ vào Baltimore $V_{\text{wait}} = \{i \in V \mid x_i^* = 0\}$. Lịch trình và thứ tự qua luồng chính thức là dãy $\sigma(x^*, \pi^*)$ cùng các mốc thời điểm vào luồng $s_{i_j}^*$ thu được từ bộ giải mã ở công thức (10) và (11).

Khi cả nghiệm tốt nhất $S^*$ lẫn phương án cơ sở đều khả thi trong kỳ $[0, H]$ và phương án cơ sở có tổng số lô quy đổi giao trễ $W_{\text{late}}^{\text{base}} > 0$ (chẳng hạn khi toàn bộ tàu cùng chờ tại Baltimore hoặc chuyển cảng theo thứ tự tàu đến trước đi trước), mức giảm tuyệt đối $\Delta W$ và tỷ lệ giảm tương đối $\eta_W$ được tính theo:

$$\Delta W = W_{\text{late}}^{\text{base}} - W_{\text{late}}^*, \qquad \eta_W = \frac{W_{\text{late}}^{\text{base}} - W_{\text{late}}^*}{W_{\text{late}}^{\text{base}}} \times 100\% \tag{21}$$

Nếu phương án cơ sở không đủ suất thông qua luồng để xếp hết tàu trước khi kết thúc kỳ $H$, hệ thống ghi nhận phương án cơ sở ở trạng thái bất khả thi và không tính hai chỉ số ở công thức (21). Khi cả hai cùng khả thi, vì $w_i$ được quy đổi từ kích thước tàu nên $\Delta W$ và $\eta_W$ thể hiện mức giảm số lô hàng quy đổi giao trễ so với phương án cơ sở trong kịch bản mô phỏng.
