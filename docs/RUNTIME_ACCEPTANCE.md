# 0.4.0 采集执行与真实验收

核查日期2026-11-06，Asia/Shanghai。本次实现代码与真实页面试点，不是全四川采集完成证明。

## 已实现

- 009、010增量表，保留既有数据库和来源隔离。
- collection_queue/collection_worker：幂等任务、单设备租约、令牌核验、检查点、事件、排队取消和显式执行一项任务；过期UI租约转needs_review，不自动重放旧页面。原有设备门禁与OS文件锁继续生效。
- live_menu：核对新近原生地址、门店发现和完整店名；从已核实首页的唯一可见门店进入，或从当前目标店开始；有界读取分类与商品，不加购或结算。头部折叠/分类被压在底部时有界调整真实容器；滚动改变选中分类时记录边界缺口。
- 菜单解析：支持直接报价与选规格卡片；缺名称、只有月售或金额的截断卡片不作为商品。神券价、新客价、会员价、券后或预估价不转换普通标价。
- variant_selector：真实“已选规格”摘要解析，可见单选组合有界遍历、选择回读、规格联动变化停止；多选小料/未知布局转复核。没有证明全部选项可见，因此始终不宣称全部规格完成。
- price_qualification：基于证据核验本地报价，支持明确包装的直接报价、已选规格摘要的普通价。不可见平台商品/SKU标识留空；本地报价按会话隔离，confidence=observed_local_offer，不伪造平台SKU身份。
- 控制台“采集执行”、查询API、带条件啤酒观测CSV、普通报价CSV的规格/证据字段，以及SQLite一致性备份。

## 真实运行

Doctor：Windows11、Python3.12.14、JDK21.0.13、Node22.23.4、Appium3.8.0、emulator-5554在线、WHPX可用，无连接阻塞。复用已有环境，没有重置模拟器或登录。

金牛万达广场重新通过原生地点和外卖配送回读，确认包括6df7ade46aa1bcbd00da0f8c、b186fb7307af70d55c9dccad。实际美食目录0649862fef0242d59998f9b473f63d6e新增2家餐厅，累计14条本地商家记录。

东坡树下菜单实际读取4页，会话11beb905f81743b7852a797e4bac5a53，状态partial。非啤酒饮品规格弹窗e7017597b21c4faf8ad140e0b5ff58ca显示默认中杯、标准冰、五分糖；实际选择七分糖后c153f8fe97cc400aa2dae3731eb9f141回读成功。价格是神券价，普通display_price为空；多选小料待适配，未生成啤酒报价。

任务b6e28a1be05eee9f31434f2c通过队列实际执行七楽菜单6页，结果partial，会话7051821d5d2d469386c77ac437ca0d4c，attempt_count=1。此轮发现滚动会改变类别选中态，后续代码已增加类别边界检查，不据容器结果宣称目录完整。

正常选择解腻饮品后，85c2f73177ff45d4a6e379f087b76e69实际读取韩国Cass凯狮啤酒、¥7神券价、另一个¥12金额。卡片缺容量，优惠金额不提升为普通价。商品详情168c501b250947aa9f30ccca54d47c15同样未提供容量文本，没有根据图片罐型猜规格。

真实统计：4个food配送确认地点、14条本地商家记录、4家部分菜单访问、0完整菜单、1条本轮food啤酒条件报价、1份本轮原生规格回读、0正式普通啤酒报价。此前5条零售啤酒卡片继续独立待核实。早期14条缺完整商品名的菜单观测已标记needs_review_clipped_name并登记复核，保留原始证据。

## 运行

```powershell
. ./scripts/use_toolchain.ps1
# 控制台只展示/调度本机数据，不启动无限爬取
./scripts/run_console.ps1 -Port 8017

# 从正常外卖首页/地址页原生确认地点
.venv/Scripts/python.exe -m beer_system.cli navigate-food-address --district-code 510106 --query '金牛万达广场' --output data/current_food_binding.json

# 使用刚得到的确认ID和已发现门店ID
.venv/Scripts/python.exe -m beer_system.cli collect-current-menu --shop-id '<门店ID>' --confirmation-id '<新近确认ID>' --page-limit 10 --action-limit 30 --output data/menu_result.json

# 执行一项已通过控制台/API加入的任务；无任务返回idle
./scripts/run_live.ps1 -Once
.venv/Scripts/python.exe -m beer_system.cli menu-backlog

# 备份路径必须尚不存在，包含WAL中已提交的数据
.venv/Scripts/python.exe -m beer_system.cli backup-db --output data/backups/beer-unique-name.db
```

控制台 http://127.0.0.1:8017 ，API文档/api/docs。地址确认过期、页面或身份不符时待复核，不放宽核对继续。排队不等于自动启动。

GET /api/v1/collection/ 下的tasks、menu-backlog、menu-sessions、variant-inspections、beer-observations、qualified-prices查询记录。POST /api/v1/collection/tasks创建任务，/collection/run-one执行一项，/collection/tasks/{id}/cancel取消排队任务。

/api/v1/exports/beer-observations.csv包含未核实/条件金额及语义；/api/v1/exports/prices.csv为价格快照，带来源、置信度、规格和证据。不得把两个导出当成同一价格口径。

## 尚未完成

| 验收项 | 当前结果 |
|---|---|
| 全四川商家/啤酒完整数据 | 未完成，没有可核对的全平台门店底册 |
| 成都3地址×2频道 | food已有4点；flash原生地址确认未通过 |
| 所有分类/全部实际规格 | 仅部分读取，分类边界、多选和未知布局仍有缺口 |
| 本轮真实啤酒普通价入库 | 未通过；Cass页面为神券价且缺容量，正式价格仍0 |
| 全市州自动选址 | 其它城市布局/简称需真实取证，不能套用成都结果 |
| 自动断点续采 | 已保存检查点；过期转复核，未实现跨进程无人安全恢复 |
| 网络协议取数 | 未接入；当前端点未验证，不实施私有签名或访问限制绕过 |
| SQLAlchemy/Alembic/PostgreSQL | 未迁移，仍SQLite增量脚本 |
| React、XLSX、远程鉴权 | 未完成；现有本机中文控制台与CSV可用 |

后续优先验收一家啤酒门店的普通价及全部实际规格，补flash独立地址，再扩大市州和多地点。不能用代码已实现代替真实业务验收。

## 本次校验

226 tests passed（1项上游Starlette弃用警告）；mypy35源文件通过；JS语法、Python编译、pip check通过。离线collect-demo在独立临时库运行，synthetic门店2家，不写真实库。8017接口与浏览器实际验证正常，条件观测CSV1条，普通报价CSV0条；在线备份integrity_check=ok。
