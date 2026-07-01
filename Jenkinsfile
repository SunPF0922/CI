/*
 * Jenkins Pipeline — MCP 项目 CI 流水线
 *
 * 流程：检测代码变更 → 安装依赖 → 启动服务 → 跑接口测试 → 出 Allure 报告
 *
 * Jenkins 配置：
 *   1. 新建 Item → Pipeline
 *   2. Definition: Pipeline script from SCM
 *   3. SCM: Git → https://github.com/SunPF0922/CI.git
 *   4. Script Path: Jenkinsfile（即本文件）
 *   5. 构建触发器 → 勾选 Poll SCM → Schedule 填 H/1 * * * *
 */

pipeline {
    agent any

    environment {
        // MCP 项目路径（Jenkins 工作区会自动检出）
        MCP_DIR = "${WORKSPACE}"

        // 测试框架路径（独立目录，不随仓库一起）
        TEST_DIR = "D:\\workspace\\Claude\\Jenkins"
    }

    stages {
        stage('① 安装 MCP 依赖') {
            steps {
                bat """
                    cd /d "${MCP_DIR}"
                    pip install -r requirements.txt -q
                """
            }
        }

        stage('② 启动 MCP 服务') {
            steps {
                bat """
                    cd /d "${MCP_DIR}"
                    start /B python app.py > mcp_server.log 2>&1
                """
                // 等待服务就绪
                script {
                    def ready = false
                    for (def i = 0; i < 30; i++) {
                        try {
                            bat "curl -s http://127.0.0.1:5000/login > nul"
                            ready = true
                            break
                        } catch (Exception e) {
                            sleep 1
                        }
                    }
                    if (!ready) {
                        error "MCP 服务启动超时"
                    }
                    echo "MCP 服务已就绪 ✓"
                }
            }
        }

        stage('③ 安装测试依赖') {
            steps {
                bat """
                    cd /d "${TEST_DIR}"
                    pip install -r requirements.txt -q
                """
            }
        }

        stage('④ 跑接口测试') {
            steps {
                bat """
                    cd /d "${TEST_DIR}"
                    pytest
                """
            }
        }

        stage('⑤ 生成 Allure 报告') {
            steps {
                script {
                    try {
                        allure includeProperties: false,
                              results: [[path: "${TEST_DIR}/allure-results"]]
                    } catch (Exception e) {
                        echo "Allure 报告生成跳过（未安装 Allure 插件）"
                        echo "手动: allure generate ${TEST_DIR}/allure-results -o ${TEST_DIR}/allure-report --clean"
                    }
                }
            }
        }
    }

    post {
        always {
            bat """
                taskkill /F /IM python.exe /FI "WINDOWTITLE eq python*" 2>nul || exit 0
            """
        }
        failure {
            echo "❌ 流水线执行失败，请查看日志"
        }
        success {
            echo "✅ 流水线执行成功！"
        }
    }
}
