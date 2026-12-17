"use strict";

const openstax = "https://openstax.org/books/";
const roadmap = [
  {
    title:"Đọc số liệu",
    topics:[
      {
        id:"units", title:"Đại lượng, đơn vị và tỉ lệ", domain:"physics",
        goal:"Đổi hai số đo chiều dài về cùng đơn vị rồi giải thích tỉ số của chúng.",
        prompt:"Một vật dài 240 cm, vật kia dài 2 m. Vật thứ nhất dài gấp mấy lần vật thứ hai?",
        practice:"Một số đo gồm trị số và đơn vị. Đổi đơn vị làm trị số thay đổi, còn chiều dài của vật giữ nguyên. So sánh hai chiều dài nên bắt đầu bằng cách đổi về cùng đơn vị.\n\nVí dụ tự tạo: 1 m = 100 cm, nên 240 cm = 2,4 m. Chia 2,4 m cho 2 m được 1,2. Vật thứ nhất dài gấp 1,2 lần vật thứ hai.\n\nĐơn vị mét triệt tiêu vì đây là tỉ số của hai số đo cùng loại, đã đổi về cùng đơn vị. Nếu chia chiều dài cho thời gian, kết quả có đơn vị kết hợp, chẳng hạn m/s.",
        transfer:"Vật A dài 150 cm, vật B dài 0,75 m. A dài gấp mấy lần B? Vì sao đơn vị biến mất trong tỉ số?",
        solution:"150 cm = 1,50 m. Tỉ số 1,50 m / 0,75 m = 2. Cùng đơn vị mét ở tử và mẫu nên triệt tiêu.",
        recap:"Đổi về cùng đơn vị rồi chia hai đại lượng cùng loại.",
        hints:["Xác định đại lượng đang được so sánh và đơn vị của mỗi số đo.", "Chọn mét hoặc centimét làm đơn vị chung.", "Đổi một số đo bằng quan hệ 1 m = 100 cm trước khi chia.", "Nếu vật thứ nhất dài 100 cm và vật thứ hai dài 1 m, tỉ số phải là bao nhiêu?"],
        review:["Hai dây dài lần lượt 2,5 m và 50 cm. Dây thứ nhất dài gấp mấy lần dây thứ hai?", "50 cm = 0,50 m. Lấy 2,5 m chia 0,50 m, được tỉ số 5."],
        reference:["College Physics 2e · §1.2 Physical Quantities and Units", "college-physics-2e/pages/1-2-physical-quantities-and-units"]
      },
      {
        id:"graphs", title:"Đọc đồ thị và tốc độ thay đổi", domain:"math",
        goal:"Đọc đơn vị ở hai trục và tính tốc độ thay đổi trung bình giữa hai thời điểm.",
        prompt:"Mực nước tăng từ 8 cm lên 14 cm trong 3 phút. Trung bình mỗi phút tăng bao nhiêu?",
        practice:"Vẽ thời gian trên trục ngang và mực nước trên trục dọc. Độ dốc trung bình giữa hai điểm là độ thay đổi trục dọc chia cho độ thay đổi trục ngang. Đơn vị kết quả cũng lấy bằng đơn vị trục dọc chia cho đơn vị trục ngang.\n\nVí dụ tự tạo: mực nước tăng 14 cm − 8 cm = 6 cm trong 3 phút. Tốc độ tăng trung bình là 6 cm chia 3 phút, bằng 2 cm/phút.\n\nHai lần đo đầu và cuối chưa cho biết tốc độ tại từng thời điểm. Chẳng hạn, nước có thể tăng dần hoặc tăng nhanh lúc đầu rồi đứng yên. Hai quá trình có cùng độ dốc trung bình nếu chúng có cùng hai mốc đo.",
        transfer:"Mực nước cũng tăng 6 cm nhưng mất 6 phút. Tốc độ trung bình là bao nhiêu và dùng đơn vị nào?",
        solution:"6 cm / 6 phút = 1 cm/phút. Đây là tốc độ thay đổi trung bình giữa hai lần đo.",
        recap:"Tốc độ thay đổi trung bình là chênh lệch trục dọc chia chênh lệch trục ngang.",
        hints:["Xác định đại lượng trên từng trục và đơn vị của nó.", "Lấy giá trị mực nước cuối trừ giá trị đầu.", "Chia phần mực nước thay đổi cho 3 phút.", "Nếu cả hai lần đo giống nhau, độ dốc trung bình bằng bao nhiêu? Điều đó cho biết gì về khoảng giữa?"],
        review:["Vị trí tăng từ 5 m lên 17 m trong 4 giây. Tính vận tốc trung bình và giải thích đơn vị.", "Vận tốc trung bình là (17 − 5) m / 4 s = 3 m/s."],
        reference:["College Physics 2e · §2.8 Graphical Analysis", "college-physics-2e/pages/2-8-graphical-analysis-of-one-dimensional-motion"]
      },
      {
        id:"concentration", title:"Nồng độ và pha loãng", domain:"chemistry",
        keywords:"nồng độ|pha loãng|molarity|dilution|solute|moles per liter",
        goal:"Phân biệt lượng chất tan với nồng độ. Dự đoán nồng độ đổi thế nào khi pha loãng.",
        prompt:"Thêm dung môi để thể tích dung dịch tăng gấp đôi. Nếu lượng chất tan giữ nguyên, nồng độ thay đổi thế nào?",
        recap:"Mỗi lít chứa bao nhiêu mol phụ thuộc vào cả lượng chất tan và thể tích dung dịch.",
        practice:"Nồng độ mol (molarity) đo số mol chất tan trên mỗi lít dung dịch. Gọi lượng chất tan là n và thể tích dung dịch là V, ta có C = n/V. Hãy xem C là một tỉ số, giống như số phần chia trên mỗi đơn vị thể tích.\n\nKhi pha loãng bằng dung môi trong mô hình này, số mol chất tan giữ nguyên. Nếu V tăng gấp đôi, cùng lượng chất tan được phân bố trong thể tích gấp đôi nên C còn một nửa. Ví dụ tự tạo: hòa 0,30 mol chất tan trong thể tích cuối 0,50 L thì C = 0,60 mol/L. Nếu thể tích cuối là 1,00 L và n giữ nguyên, C = 0,30 mol/L.\n\nĐiều kiện dùng C₁V₁ = C₂V₂ là số mol chất tan của phần đang xét được giữ nguyên. Khi có thêm chất tan hoặc chất tan bị mất, hãy kiểm kê n trước khi tính lại C.",
        hints:["Gọi tên lượng được giữ nguyên và lượng đang thay đổi.", "Viết nồng độ thành tỉ số có thể tích dung dịch ở mẫu.", "Thay V trong công thức C = n/V bằng 2V rồi so sánh.", "Nếu cả số mol và thể tích đều gấp đôi, kết luận có giống pha loãng không?"],
        transfer:"Một dung dịch 250 mL có nồng độ 0,40 mol/L. Thêm dung môi đến 1,00 L, giữ nguyên chất tan. Nồng độ cuối là bao nhiêu?",
        solution:"Lượng chất tan là 0,40 mol/L × 0,250 L = 0,100 mol. Chia cho 1,00 L được 0,100 mol/L. Kết quả chỉ áp dụng khi lượng chất tan giữ nguyên.",
        review:["Hai dung dịch cùng chứa 0,20 mol chất tan nhưng có thể tích 0,50 L và 2,00 L. So sánh nồng độ.", "Nồng độ lần lượt là 0,40 và 0,10 mol/L. Dung dịch thứ nhất đậm đặc gấp 4 lần."],
        reference:["Chemistry 2e · §3.3 Molarity", "chemistry-2e/pages/3-3-molarity"]
      }
    ]
  },
  {
    title:"Hiểu cơ thể từ tế bào",
    topics:[
      {
        id:"anatomy", title:"Tư thế và mặt phẳng giải phẫu", domain:"medicine",
        keywords:"tư thế giải phẫu|mặt phẳng giải phẫu|anatomical position|sagittal plane|frontal plane",
        goal:"Dùng tư thế giải phẫu chuẩn để mô tả vị trí và mặt phẳng.",
        prompt:"Bạn sẽ diễn đạt vị trí của đầu gối so với cổ chân bằng thuật ngữ nào? Vì sao?",
        recap:"Chọn mốc chuẩn trước khi gọi hướng, vị trí hoặc mặt phẳng.",
        practice:"Tư thế giải phẫu (anatomical position) là mốc quy ước để mô tả cơ thể. Hãy hình dung người đứng thẳng, nhìn trước, hai tay dọc thân và lòng bàn tay hướng trước. Các từ chỉ hướng dựa trên cơ thể của người được mô tả.\n\nVới một chi, gần gốc (proximal) chỉ vị trí gần chỗ chi gắn vào thân hơn, còn xa gốc (distal) chỉ vị trí xa hơn. Theo mốc đó, đầu gối gần gốc hơn cổ chân. Cùng một cấu trúc có thể gần gốc so với một mốc và xa gốc so với mốc khác.\n\nMặt phẳng dọc (sagittal) chia các phần trái và phải, mặt phẳng trán (frontal) chia trước và sau, còn mặt phẳng ngang (transverse) chia trên và dưới. Chọn mặt phẳng theo phần cơ thể mà bạn muốn mô tả.",
        hints:["Gọi tên hai cấu trúc cần so sánh.", "Chọn gốc chi dưới làm mốc.", "Đi từ thân ra dọc chi dưới và xem cấu trúc nào gặp trước.", "Nếu đổi mốc so sánh từ cổ chân sang hông, từ mô tả đầu gối sẽ đổi thế nào?"],
        transfer:"Khuỷu tay nằm thế nào so với cổ tay và so với vai theo trục gần gốc–xa gốc?",
        solution:"Khuỷu tay gần gốc hơn cổ tay và xa gốc hơn vai. Mỗi nhận xét dùng cấu trúc được so sánh làm mốc tương đối.",
        review:["Mặt phẳng nào chia phần trước và phần sau cơ thể? Mặt phẳng nào chia phần trái và phần phải?", "Mặt phẳng trán chia trước–sau. Mặt phẳng dọc chia trái–phải."],
        reference:["Anatomy and Physiology 2e · §1.6 Anatomical Terminology", "anatomy-and-physiology-2e/pages/1-6-anatomical-terminology"]
      },
      {
        id:"membrane", title:"Màng tế bào và vận chuyển", domain:"medicine",
        keywords:"màng tế bào|khuếch tán|cell membrane|diffusion|osmosis|facilitated diffusion",
        goal:"Giải thích chất nào đi qua màng, đi theo hướng nào và trong điều kiện nào.",
        prompt:"Nếu tăng chênh lệch nồng độ của một chất qua màng, cần biết thêm điều gì để dự đoán chất đó có đi qua màng không?",
        recap:"Kiểm tra lực thúc đẩy và đường qua màng trước khi dự đoán dòng chất.",
        practice:"Màng tế bào gồm lớp kép lipid và protein màng. Hãy tách hai câu hỏi: có chênh lệch nào thúc đẩy chất di chuyển và chất có đường đi qua màng hay không? Chênh lệch nồng độ của một chất trung hòa có thể làm xuất hiện dòng khuếch tán ròng nếu chất qua được màng.\n\nMột số phân tử nhỏ không phân cực như O₂ có thể đi qua lớp lipid. Với glucose qua màng theo cơ chế khuếch tán được hỗ trợ (facilitated diffusion), cần protein vận chuyển phù hợp. Sự hỗ trợ đó cho chất một đường đi mà vẫn là vận chuyển thụ động.\n\nĐiều kiện đổi theo loại chất. Đối với ion, cần tính cả điện thế qua màng khi xét hướng vận chuyển thụ động. Nếu không có đường cho chất qua, biết nồng độ hai bên vẫn chưa đủ để kết luận có dòng qua màng.",
        hints:["Tách chênh lệch giữa hai bên khỏi tính thấm của màng.", "Xác định chất đang xét là phân tử trung hòa hay ion.", "Hỏi chất có thể đi qua lớp lipid hay cần một protein phù hợp.", "Nếu độ chênh tăng nhưng không có đường qua màng cho chất đó, chất có khuếch tán qua không?"],
        transfer:"Hai phía của một màng mô hình chứa một chất tan trung hòa, phía A có nồng độ cao hơn. Khi màng trở nên thấm với chất này, dòng ròng ban đầu đi hướng nào? Nếu màng lại không thấm thì sao?",
        solution:"Khi màng thấm, dòng khuếch tán ròng ban đầu đi từ A sang B. Khi màng không thấm với chất đó, không có dòng qua màng trong mô hình.",
        review:["Glucose ở ngoài nhiều hơn trong. Màng mô hình chặn glucose và không có protein vận chuyển glucose. Chỉ riêng chênh lệch nồng độ có đủ để glucose đi qua không?", "Chưa đủ. Màng cần một đường qua phù hợp. Nếu có chất vận chuyển hỗ trợ theo chênh lệch nồng độ thì mới có thể có dòng ròng trong mô hình."],
        reference:["Anatomy and Physiology 2e · §3.1 The Cell Membrane", "anatomy-and-physiology-2e/pages/3-1-the-cell-membrane"]
      },
      {
        id:"homeostasis", title:"Nội môi và vòng phản hồi", domain:"medicine",
        keywords:"nội môi|hằng định nội môi|phản hồi âm|homeostasis|negative feedback",
        goal:"Vẽ chuỗi từ biến được điều hòa đến bộ phận cảm nhận và đáp ứng.",
        prompt:"Khi một phòng nóng hơn mốc và máy làm mát bật, phần nào của đáp ứng giúp giảm sai lệch ban đầu?",
        recap:"Phản hồi âm tạo đáp ứng làm giảm sai lệch của biến được điều hòa.",
        practice:"Nội môi (homeostasis) là sự duy trì các biến bên trong cơ thể trong phạm vi phù hợp dù điều kiện thay đổi. Một vòng phản hồi gồm biến được theo dõi, bộ phận cảm nhận, trung tâm điều khiển và bộ phận thực hiện đáp ứng.\n\nDựng chuỗi từ đầu: biến lệch → cảm nhận sự lệch → điều khiển đáp ứng → đáp ứng tác động lại biến. Gọi là phản hồi âm (negative feedback) khi tác động sau cùng làm giảm sai lệch ban đầu. Ở ví dụ điều hòa thân nhiệt trong giáo trình, khi cơ thể nóng lên, tăng tỏa nhiệt giúp chống lại chiều tăng ban đầu.\n\nVí dụ tự tạo để hình dung: máy làm mát bật khi phòng cao hơn mốc, sau đó giảm nhiệt độ phòng. Khi đổi hướng sai lệch hoặc khi bộ phận đo dữ liệu sai, hãy lần theo chuỗi để dự đoán hệ thống đáp ứng thế nào.",
        hints:["Xác định biến đang được điều hòa.", "Ghi chiều lệch ban đầu, cao hay thấp hơn phạm vi mong muốn.", "Tìm bước cuối làm biến quay về gần mốc.", "Nếu đáp ứng làm biến lệch xa hơn theo cùng chiều, vòng đó còn là phản hồi âm không?"],
        transfer:"Một buồng thử ấm lên quá mốc. Bộ đo đúng và bộ điều khiển gửi lệnh, nhưng thiết bị làm mát hỏng. Vòng bị đứt ở mắt xích nào?",
        solution:"Bộ phận thực hiện đáp ứng bị hỏng. Có đo và có lệnh nhưng mất tác động làm giảm nhiệt độ, nên vòng không hoàn tất.",
        review:["Bộ điều khiển tăng sưởi khi phòng đang nóng hơn mốc. Xét riêng tác động này lên nhiệt độ, đây có phải là phản hồi âm không?", "Không. Đáp ứng làm sai lệch theo chiều tăng lớn hơn. Phản hồi âm cần có tác động làm giảm sai lệch."],
        reference:["Anatomy and Physiology 2e · §1.5 Homeostasis", "anatomy-and-physiology-2e/pages/1-5-homeostasis"]
      }
    ]
  },
  {
    title:"Nối sang phục hồi chức năng",
    topics:[
      {
        id:"torque", title:"Lực, cánh tay đòn và mômen", domain:"physics",
        keywords:"mômen lực|mô men lực|cánh tay đòn|torque|moment arm|lever arm",
        goal:"Xác định trục quay và dùng lực cùng cánh tay đòn để dự đoán mômen.",
        prompt:"Nếu độ lớn của lực giữ nguyên, đổi khoảng cách vuông góc từ trục quay đến đường tác dụng của lực sẽ ảnh hưởng mômen thế nào? Hãy phác hình.",
        recap:"Mômen quanh trục phụ thuộc lực và khoảng cách vuông góc tới đường tác dụng.",
        practice:"Mômen lực (torque) đặc trưng cho tác dụng làm quay của một lực quanh trục đang xét. Bắt đầu bằng cách chọn trục, vẽ đường tác dụng theo hướng của lực rồi đo đoạn ngắn nhất từ trục đến đường đó. Đoạn vuông góc là cánh tay đòn.\n\nTrong mô hình phẳng, độ lớn mômen của một lực là F × d với d là cánh tay đòn. Ví dụ tự tạo: lực 20 N và d = 0,20 m cho 4 N·m. Giữ nguyên lực, tăng d lên 0,40 m thì mômen lên 8 N·m. Hướng quay cần được xét riêng so với trục đã chọn.\n\nMột lực đi qua trục có d = 0, ngay cả khi điểm đặt ở xa trục. Khi phân tích một động tác, vẽ trục và đường tác dụng trước. Muốn suy ra mômen tổng cần biết các lực liên quan và chiều mômen của chúng.",
        hints:["Đánh dấu trục quay trước khi đo khoảng cách.", "Kéo dài đường qua điểm đặt theo hướng của lực.", "Đo đoạn vuông góc từ trục đến đường lực. Giữ F cố định trong phép so sánh.", "Với cùng điểm đặt, thử đổi hướng lực để đường tác dụng đi qua trục."],
        transfer:"Hai lực 15 N đặt cách trục 0,40 m. Lực A vuông góc với thanh, đường tác dụng của lực B đi qua trục. Tính độ lớn mỗi mômen.",
        solution:"Lực A có d = 0,40 m nên mômen là 6 N·m. Lực B có d = 0 nên mômen quanh trục bằng 0.",
        reference:["College Physics 2e · §9.2 The Second Condition for Equilibrium", "college-physics-2e/pages/9-2-the-second-condition-for-equilibrium"]
      },
      {
        id:"motor", title:"Điều khiển vận động", domain:"medicine",
        keywords:"điều khiển vận động|motor control|motor response|sensory feedback|motor command",
        goal:"Giải thích vai trò của tín hiệu cảm giác và lệnh vận động trong một nhiệm vụ đơn giản.",
        prompt:"Khi đứng lên từ ghế thấp, bạn sẽ quan sát hoặc đo dữ kiện nào để kiểm tra giả thuyết về cách cơ thể điều chỉnh động tác?",
        recap:"Tách mục tiêu vận động, lệnh tới cơ và thông tin cảm giác quay về.",
        practice:"Điều khiển vận động (motor control) nối mục tiêu, tín hiệu thần kinh và chuyển động thực tế. Mô hình nhập môn đặt ba câu hỏi: cơ thể định làm gì, lệnh tới cơ tổ chức hành động như thế nào và thông tin cảm giác báo điều gì đang xảy ra? Giáo trình phân biệt các thành phần xử lý cảm giác và đường lệnh vận động.\n\nThông tin cảm giác bản thể (proprioception) cung cấp thông tin về vị trí và chuyển động của cơ thể. Hệ thần kinh có thể dùng thông tin cảm giác cùng với thông tin về lệnh để điều chỉnh vận động. Đây là một cách nối khái niệm phản hồi với nhiệm vụ vận động.\n\nVí dụ tự tạo: quan sát một người đứng lên từ ghế, rồi thử đặt câu hỏi về ảnh hưởng của chiều cao ghế. Giữ vị trí chân và yêu cầu vận động giống nhau khi so sánh. Có thể ghi góc thân theo thời gian hoặc thời điểm rời ghế. Quan sát một góc hay một thời điểm chỉ là dữ kiện về chuyển động. Muốn kết luận về cơ chế thần kinh cần bằng chứng phù hợp hơn.",
        hints:["Phân biệt mục tiêu đứng lên với điều bạn có thể quan sát được.", "Chọn một yếu tố để đổi, rồi ghi các yếu tố cần giữ ổn định.", "Chọn một biến đo ở cùng thời điểm của hai lần thực hiện.", "Nếu hai lần có cùng góc thân, điều đó đã đủ để biết chúng dùng cùng tín hiệu thần kinh chưa?"],
        transfer:"Bạn muốn kiểm tra ảnh hưởng của vị trí bàn chân khi đứng lên khỏi ghế. Hãy chọn một biến giữ nguyên, một biến quan sát và nêu một giới hạn của phép so sánh.",
        solution:"Có thể giữ cố định chiều cao ghế và quan sát góc thân lúc rời ghế. Phép đo mô tả hành vi ở thời điểm đó. Một góc đơn lẻ chưa cho biết cách lệnh thần kinh hoặc hoạt động cơ tạo ra chuyển động.",
        review:["Sau khi thay vị trí chân, góc thân quan sát được đổi. Dữ kiện đó cho phép bạn kết luận điều gì và còn cần gì để kiểm tra cơ chế?", "Có thể mô tả góc thân thay đổi trong điều kiện thử. Cần giữ hoặc ghi các yếu tố khác và thu thêm bằng chứng phù hợp nếu muốn giải thích vai trò của cơ hay tín hiệu thần kinh."],
        reference:["Anatomy and Physiology 2e · §14.3 Motor Responses", "anatomy-and-physiology-2e/pages/14-3-motor-responses"]
      }
    ]
  }
];
const roadmapTopics = roadmap.flatMap(phase => phase.topics);


const knowledgeLinks = {
  graphs:{units:"Đọc độ dốc cùng đơn vị của hai trục."},
  concentration:{units:"Chia lượng chất tan cho thể tích với đơn vị nhất quán."},
  membrane:{concentration:"Phân biệt chênh lệch nồng độ với đường đi qua màng."},
  homeostasis:{graphs:"Theo dõi sai lệch của biến bằng đồ thị thời gian."},
  torque:{units:"Đổi đơn vị lực và khoảng cách trước khi tính."},
  motor:{anatomy:"Mô tả tư thế và chuyển động theo mốc giải phẫu.",
    torque:"Tách câu hỏi về lực và trục quay khi phân tích động tác.",
    homeostasis:"Dùng ý tưởng phản hồi để đặt câu hỏi về thông tin cảm giác."}
};

function knowledgeBlock(topic, checked) {
  const used = new Set([topic.id]);
  const prerequisites = [];
  function addPrerequisites(id) {
    for (const [idBefore, reason] of Object.entries(knowledgeLinks[id] ?? {})) {
      if (used.has(idBefore)) continue;
      const before = roadmapTopics.find(item => item.id === idBefore);
      if (!before) continue;
      used.add(idBefore);
      addPrerequisites(idBefore);
      prerequisites.push({topic:before, reason, checked:checked.has(idBefore)});
    }
  }
  addPrerequisites(topic.id);
  const leadsTo = roadmapTopics.filter(item => Object.hasOwn(knowledgeLinks[item.id] ?? {}, topic.id));
  return {topic, prerequisites, leadsTo};
}

function reviewKey(session) {
  return session.guideId ? "topic:" + session.guideId : "source:" + session.sourceId;
}

function latestReviewSessions(sessions) {
  const latest = new Map();
  for (const session of [...sessions].reverse()) {
    const key = reviewKey(session);
    if (!latest.has(key)) latest.set(key, session);
  }
  const openSources = new Set(sessions.filter(session => session.stage < 4).map(reviewKey));
  return [...latest.values()].filter(session => session.stage === 4 && !openSources.has(reviewKey(session)));
}

function roadmapChecked(sessions) {
  return new Set(sessions.filter(session => session.stage === 4 && session.result === "self-reported")
    .map(session => session.guideId));
}

function recommendNext(state, now) {
  const resume = state.sessions.find(session => session.id === state.active && session.stage < 4)
    ?? state.sessions.findLast(session => session.stage < 4);
  if (resume) return {kind:"resume", session:resume};

  const latest = latestReviewSessions(state.sessions);
  const due = latest.filter(session => Number.isFinite(session.dueAt) && session.dueAt <= now)
    .sort((a, b) => Number(b.result === "gap") - Number(a.result === "gap") || a.dueAt - b.dueAt)[0];
  if (due) return {kind:"review", session:due};

  const checked = roadmapChecked(state.sessions);
  const topic = roadmapTopics.find(item => !checked.has(item.id));
  if (!topic) return {kind:"complete"};

  const gap = latest.find(session => session.guideId === topic.id && session.result === "gap");
  return gap ? {kind:"practice", session:gap, topic} : {kind:"learn", topic};
}


const torqueChecks = {
  axis:{
    prompt:"Một thanh có hai giá đỡ A và B. Tay tác dụng lực vuông góc tại điểm P, cách A 0,20 m và B 0,40 m. Với lực 15 N, tính độ lớn mômen quanh B. Bạn chọn khoảng cách nào?",
    solution:"Chọn B vì câu hỏi xét quay quanh B. Cánh tay đòn là 0,40 m và mômen có độ lớn 15 × 0,40 = 6 N·m."
  },
  arm:{
    prompt:"Bạn đẩy cửa theo phương hướng thẳng qua bản lề. Điểm đặt lực cách bản lề 0,50 m. Cánh tay đòn và mômen quanh bản lề bằng bao nhiêu?",
    solution:"Khoảng cách vuông góc từ trục đến đường tác dụng bằng 0. Mômen quanh bản lề bằng 0 dù điểm đặt ở cách trục 0,50 m."
  },
  force:{
    prompt:"Một lực 12 N có cánh tay đòn 0,50 m. Nếu đổi thành lực 20 N và giảm cánh tay đòn còn 0,20 m, độ lớn mômen đổi thế nào?",
    solution:"Mômen ban đầu là 12 × 0,50 = 6 N·m. Mômen mới là 20 × 0,20 = 4 N·m."
  },
  condition:{
    prompt:"Ở cùng một vị trí trên tay nắm cửa, so sánh đẩy vuông góc với cửa và đẩy hướng thẳng vào bản lề. Cách nào tạo mômen quanh bản lề lớn hơn khi lực bằng nhau?",
    solution:"Đẩy vuông góc tạo cánh tay đòn lớn hơn. Đẩy dọc đường qua bản lề cho cánh tay đòn bằng 0."
  }
};

function guidedReviewPrompt(session, topic) {
  if (topic.id !== "torque") {
    const prompts = {
      axis:"Chỉ rõ đối tượng hoặc mốc dùng để phân tích. Thử đổi mốc rồi giải thích kết quả.",
      arm:"Vẽ lại quan hệ giữa các đại lượng. Chọn một ví dụ trong đó chúng không biến đổi cùng chiều.",
      force:"Đổi giá trị một đại lượng và giữ các điều kiện còn lại. Dự đoán kết quả rồi giải thích.",
      condition:"Tạo một trường hợp làm điều kiện áp dụng ở buổi trước không còn đúng. Dự đoán kết quả và giải thích."
    };
    return {prompt:prompts[session.priorFocus] ?? prompts.condition};
  }
  const cycle = ["condition", "force", "axis", "arm"];
  const index = session.reviewVariant ?? 0;
  const focus = session.priorFocus;
  const lastFocus = session.priorReviewFocus;
  if (typeof focus === "string" && Object.hasOwn(torqueChecks, focus) && focus !== lastFocus) return {...torqueChecks[focus], focus};
  const next = [...cycle.slice(index % cycle.length), ...cycle.slice(0, index % cycle.length)]
    .find(candidate => candidate !== lastFocus);
  return {...torqueChecks[next], focus:next};
}
