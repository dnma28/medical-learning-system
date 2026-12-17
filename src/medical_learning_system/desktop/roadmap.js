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
        practice:"Hai số đo chiều dài có thể so sánh sau khi đưa về cùng đơn vị. Vì 1 m bằng 100 cm nên 240 cm bằng 2,4 m. Chia 2,4 m cho 2 m được 1,2. Đơn vị mét triệt tiêu vì cả hai số đo đều là chiều dài. Vật thứ nhất dài gấp 1,2 lần vật thứ hai.",
        transfer:"Vật A dài 150 cm, vật B dài 0,75 m. A dài gấp mấy lần B? Vì sao đơn vị biến mất trong tỉ số?",
        solution:"150 cm = 1,50 m. Tỉ số 1,50 m / 0,75 m = 2. Cùng đơn vị mét ở tử và mẫu nên triệt tiêu.",
        reference:["College Physics 2e · §1.2 Physical Quantities and Units", "college-physics-2e/pages/1-2-physical-quantities-and-units"]
      },
      {
        id:"graphs", title:"Đọc đồ thị và tốc độ thay đổi", domain:"math",
        goal:"Đọc đơn vị ở hai trục và tính tốc độ thay đổi trung bình giữa hai thời điểm.",
        prompt:"Mực nước tăng từ 8 cm lên 14 cm trong 3 phút. Trung bình mỗi phút tăng bao nhiêu?",
        practice:"Vẽ thời gian trên trục ngang và mực nước trên trục dọc. Mực nước tăng 14 cm − 8 cm = 6 cm trong 3 phút. Tốc độ tăng trung bình là 6 cm chia 3 phút, bằng 2 cm/phút. Nếu chỉ đo ở đầu và cuối, chưa biết tốc độ tại từng thời điểm.",
        transfer:"Mực nước cũng tăng 6 cm nhưng mất 6 phút. Tốc độ trung bình là bao nhiêu và dùng đơn vị nào?",
        solution:"6 cm / 6 phút = 1 cm/phút. Đây là tốc độ thay đổi trung bình giữa hai lần đo.",
        reference:["College Physics 2e · §2.8 Graphical Analysis", "college-physics-2e/pages/2-8-graphical-analysis-of-one-dimensional-motion"]
      },
      {
        id:"concentration", title:"Nồng độ và pha loãng", domain:"chemistry",
        goal:"Phân biệt lượng chất tan với nồng độ. Dự đoán nồng độ đổi thế nào khi pha loãng.",
        prompt:"Thêm dung môi để thể tích dung dịch tăng gấp đôi. Nếu lượng chất tan giữ nguyên, nồng độ thay đổi thế nào?",
        reference:["Chemistry 2e · §3.3 Molarity", "chemistry-2e/pages/3-3-molarity"]
      }
    ]
  },
  {
    title:"Hiểu cơ thể từ tế bào",
    topics:[
      {
        id:"anatomy", title:"Tư thế và mặt phẳng giải phẫu", domain:"medicine",
        goal:"Dùng tư thế giải phẫu chuẩn để mô tả vị trí và mặt phẳng.",
        prompt:"Bạn sẽ diễn đạt vị trí của đầu gối so với cổ chân bằng thuật ngữ nào? Vì sao?",
        reference:["Anatomy and Physiology 2e · §1.6 Anatomical Terminology", "anatomy-and-physiology-2e/pages/1-6-anatomical-terminology"]
      },
      {
        id:"membrane", title:"Màng tế bào và vận chuyển", domain:"medicine",
        goal:"Dùng một ví dụ trong sách để giải thích chất nào đi qua màng, đi theo hướng nào và trong điều kiện nào.",
        prompt:"Nếu tăng chênh lệch nồng độ của một chất qua màng, cần biết thêm điều gì để dự đoán chất đó có đi qua màng không?",
        reference:["Anatomy and Physiology 2e · §3.1 The Cell Membrane", "anatomy-and-physiology-2e/pages/3-1-the-cell-membrane"]
      },
      {
        id:"homeostasis", title:"Nội môi và vòng phản hồi", domain:"medicine",
        goal:"Vẽ chuỗi từ biến được điều hòa đến bộ phận cảm nhận và đáp ứng trong một ví dụ của sách.",
        prompt:"Chọn một ví dụ phản hồi âm trong sách. Phản ứng nào làm giảm sai lệch ban đầu và bạn kiểm tra điều đó bằng cách nào?",
        reference:["Anatomy and Physiology 2e · §1.5 Homeostasis", "anatomy-and-physiology-2e/pages/1-5-homeostasis"]
      }
    ]
  },
  {
    title:"Nối sang phục hồi chức năng",
    topics:[
      {
        id:"torque", title:"Lực, cánh tay đòn và mômen", domain:"physics",
        goal:"Xác định trục quay và dùng lực cùng cánh tay đòn để dự đoán mômen.",
        prompt:"Nếu độ lớn của lực giữ nguyên, đổi khoảng cách vuông góc từ trục quay đến đường tác dụng của lực sẽ ảnh hưởng mômen thế nào? Hãy phác hình.",
        reference:["College Physics 2e · §9.2 The Second Condition for Equilibrium", "college-physics-2e/pages/9-2-the-second-condition-for-equilibrium"]
      },
      {
        id:"motor", title:"Điều khiển vận động", domain:"medicine",
        goal:"Dùng đoạn nguồn để giải thích vai trò của tín hiệu cảm giác và lệnh vận động trong một nhiệm vụ đơn giản.",
        prompt:"Khi đứng lên từ ghế thấp, bạn sẽ quan sát hoặc đo dữ kiện nào để kiểm tra giả thuyết về cách cơ thể điều chỉnh động tác?",
        reference:["Anatomy and Physiology 2e · §14.3 Motor Responses", "anatomy-and-physiology-2e/pages/14-3-motor-responses"]
      }
    ]
  }
];
const roadmapTopics = roadmap.flatMap(phase => phase.topics);

function latestReviewSessions(sessions) {
  const latest = new Map();
  for (const session of [...sessions].reverse()) {
    if (!latest.has(session.sourceId)) latest.set(session.sourceId, session);
  }
  const openSources = new Set(sessions.filter(session => session.stage < 4).map(session => session.sourceId));
  return [...latest.values()].filter(session => session.stage === 4 && !openSources.has(session.sourceId));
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
